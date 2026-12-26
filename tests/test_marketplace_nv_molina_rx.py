import pytest

from scripts import marketplace_nv_molina_rx as nv


def test_publisher_scope_held():
    pages = [""] * 58
    pages[0] = (
        "Molina Healthcare of Nevada, Inc. Marketplace 2027 Agreement and Individual Certificate of Coverage NV27EOCE"
    )
    pages[54] = (
        "six Cost Sharing levels one-month supply DME Coinsurance Preventive Preferred Generic Preferred Brand-Name Non-Preferred Specialty Durable Medical Equipment"
    )
    pages[57] = (
        "90-day supply at network retail pharmacies Eligible drugs are marked “MAIL” Brand and Generic Specialty Drugs Tier drugs are not eligible for 90-day supply"
    )
    report = nv.sources(pages, [nv.STALE], [nv.MISMATCH])
    assert len(report["drug_categories"]) == 5 and report["credit"] == 0
    with pytest.raises(ValueError):
        nv.sources(pages, [], [nv.MISMATCH])
    pages[57] = pages[57].replace("not eligible", "eligible")
    with pytest.raises(ValueError):
        nv.sources(pages, [nv.STALE], [nv.MISMATCH])


def test_source_digest_first(tmp_path):
    (tmp_path / nv.EOC[1]).write_bytes(b"invalid")
    with pytest.raises(ValueError, match="digest"):
        nv.replay(tmp_path)
