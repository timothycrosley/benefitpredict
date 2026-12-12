"""Tests for the King County data pipeline: filings, benefits, and clinic matching."""

from __future__ import annotations

import duckdb
import pytest

from benefitpredict.regions.wa.king import benefits
from benefitpredict.regions.wa.king.build import drop_outliers, estimates, network_bit, plan_rows
from benefitpredict.regions.wa.king.druglists import list_for, look_up, short_code
from benefitpredict.regions.wa.king.filings import marketplace_filings, parse_rate_schedule
from benefitpredict.regions.wa.king.medicines import MEDICINES
from benefitpredict.regions.wa.king.networks import hospital_system, needs_referral, out_of_network
from benefitpredict.regions.wa.king.prices import CARRIERS, SOURCES, PriceBook, _modifier_rank, summarize, tidy_name
from benefitpredict.regions.wa.king.registry import in_king
from benefitpredict.regions.wa.king.services import BY_ID, GROUPS, SERVICES, WHO


def test_every_filed_plan_has_benefits():
    # Counts match the state's "2027 Exchange plans by county" table for King County.
    plans, designs = plan_rows(marketplace_filings())
    assert len(plans) == 52
    assert {p["carrier"] for p in plans} == set(CARRIERS) - {"lifewise", "ambetter-select"}, "LifeWise left King County for 2027"
    for p in plans:
        assert p["design"] in designs
        assert p["premiums"] == sorted(p["premiums"]), "premiums rise with age"


def test_every_2026_plan_has_benefits():
    plans, designs = plan_rows(marketplace_filings(2026), 2026)
    assert len(plans) == 63
    assert {p["carrier"] for p in plans} == set(CARRIERS) - {"ambetter-select"}
    assert all(p["design"] in designs for p in plans)


def test_rule_shorthand():
    assert benefits.rule("$45") == {"copay": 45, "ded": False}
    assert benefits.rule("40%*") == {"coins": 0.4, "ded": True}
    with pytest.raises(ValueError):
        benefits.rule("45")


def test_silver_savings_only_ever_help():
    for rules, level in [(r, lv) for r in benefits.BY_YEAR.values() for lv in ("73", "87", "94")]:
        base = rules["cascade"]["silver"]
        better = rules["csr"][level]
        assert better["deductible"] <= base["deductible"] and better["oop_max"] <= base["oop_max"]
        for row, r in better["rules"].items():
            assert r.get("copay", 0) <= base["rules"][row].get("copay", 0), row


def test_services_are_well_formed():
    assert len(BY_ID) == len(SERVICES)
    for s in SERVICES:
        assert s.group in GROUPS and s.who in WHO
        assert s.benefit == "preventive" or s.benefit in benefits.ROWS
        assert (s.benefit == "preventive") == s.preventive


def test_rate_schedule_keeps_only_king_county_exchange_plans():
    ages = "\n".join(f"  {a}   {100 + i}.00   999.00" for i, a in enumerate(["0-14", *range(15, 65)]))
    block = "Plan Name:  {n}\nHIOS Plan ID:  87718WA217000{i}\nExchange Status:  {x}\nMetal Level:  Gold\nPlan Type:  Standardized Public\n  1   {a}\n" + ages + "\n"
    text = (
        block.format(n="Kept", i=1, x="Both inside and outside the exchange", a="Yes   King")
        + block.format(n="Off exchange", i=2, x="Outside the Exchange", a="Yes   King")
        + block.format(n="Elsewhere", i=3, x="In the exchange", a="No")
    )
    plans = parse_rate_schedule(text)
    assert [p["name"] for p in plans] == ["Kept"]
    assert (plans[0]["premiums"][0], plans[0]["premiums"][-1]) == (100.0, 150.0)


@pytest.mark.parametrize(("raw", "nice"), [
    ("PUGET SOUND GASTROENTEROLOGY, P.S.", "Puget Sound Gastroenterology"),
    ("PROLIANCE SURGEONS INC PS_1740229699", "Proliance Surgeons"),
    ("RAYUS Radiology *OZJE*", "RAYUS Radiology"),
    ("1Overlake Medical Clinics", "Overlake Medical Clinics"),
])
def test_tidy_name(raw, nice):
    assert tidy_name(raw).lower() == nice.lower()


def test_modifiers():
    assert _modifier_rank("", "") == 0
    assert _modifier_rank("26", "") is None, "reading the scan only is not the price of the scan"
    assert _modifier_rank("NU", "NU") == 0
    assert _modifier_rank("RR", "NU") is None, "a monthly rental is not the purchase price"
    assert _modifier_rank("", "RR") is None


def test_king_county_zips():
    assert in_king("98101") and in_king("98004")
    assert not in_king("98110") and not in_king("98201")


def test_outliers_and_thin_data():
    prices = {f"c{i}": {"regence": 100.0 + i} for i in range(5)} | {"odd": {"chpw": 900.0}}
    kept = drop_outliers(prices)
    assert "odd" not in kept
    est = estimates(summarize(kept))
    assert est["regence"] == {"mid": 102.0, "low": 100.0, "high": 104.0, "n": 5}
    assert est["chpw"]["est"] and est["chpw"]["mid"] == 102.0


def test_bluecard_never_sets_regence_prices():
    est = estimates(summarize({f"b{i}": {"bluecard": 50.0} for i in range(5)} | {f"r{i}": {"premera": 100.0} for i in range(5)}))
    assert est["regence"] == {"mid": 100.0, "low": 100.0, "high": 100.0, "n": 0, "est": True}


def test_published_hospital_lists_beat_rate_files():
    for name in ("UW Medical Center", "UW Physicians (UW Medicine)", "Harborview Medical Center", "Overlake Medical Clinics", "EvergreenHealth", "Virginia Mason Medical Center"):
        assert out_of_network("lifewise", name), name
        assert not out_of_network("premera", name), name
    for name in ("Swedish Medical Group", "Seattle Childrens Hospital", "Franciscan Medical Group", "St Francis Community Hospital", "The Polyclinic", "Evergreen Family Medicine"):
        assert not out_of_network("lifewise", name), name
    assert hospital_system("Swedish Health Services") == "Swedish"
    assert hospital_system("Diagnostic Services") is None


def test_kaiser_outside_groups_need_a_referral():
    for name in ("Swedish Medical Group", "Pacmed Clinics", "Washington Gastroenterology"):
        assert needs_referral("kaiser", name) and not needs_referral("premera", name)
        assert network_bit("kaiser", name) == 1 << len(SOURCES)
    assert not needs_referral("kaiser", "Kaiser Permanente Washington")
    assert network_bit("kaiser", "Kaiser Permanente Washington") == 1 << SOURCES.index("kaiser")


def test_bluecard_counts_for_regence_only_once_confirmed():
    assert network_bit("bluecard", "Performance Home Medical") == 1 << SOURCES.index("regence")
    for name in ("Lincare", "Bellevue Healthcare", "Sound Oxygen Service"):
        assert network_bit("bluecard", name) == 1 << SOURCES.index("regence")
    for name in ("Aeroflow Health", "Harborview Medical Center", "Virginia Mason Medical Center", "EvergreenHealth", "Neighborcare Health", "Navos", "MultiCare", "Overlake Medical Clinics"):
        assert out_of_network("bluecard", name) and not out_of_network("premera", name)
    assert network_bit("bluecard", "Pacmed Clinics") == 1 << SOURCES.index("bluecard")
    assert not out_of_network("bluecard", "Performance Home Medical")
    assert network_bit("bluecard", "Some Other Supplier") == 1 << SOURCES.index("bluecard")


def test_price_book_lists_only_clinics_that_do_the_work(tmp_path):
    """A dermatology office holding an MRI rate must not be listed for MRIs; nor a distant hospital."""
    con = duckdb.connect()

    def table(name: str, cols: str, rows: list[tuple]) -> None:
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        con.execute(f"CREATE OR REPLACE TABLE t({cols})")
        con.executemany(f"INSERT INTO t VALUES ({','.join('?' * len(rows[0]))})", rows)
        con.execute(f"COPY t TO '{path}' (FORMAT parquet)")

    person = lambda npi, last, tax, kind="1", org="": (npi, kind, org, "", last, "Ann", "MD", "1 Main St", "SEATTLE", "WA", "", "98101", tax, True)  # noqa: E731
    table("registry.parquet", "npi VARCHAR, kind VARCHAR, org VARCHAR, dba VARCHAR, last VARCHAR, first VARCHAR, cred VARCHAR, addr VARCHAR, city VARCHAR, state VARCHAR, phone VARCHAR, zip VARCHAR, tax VARCHAR, king BOOLEAN", [
        person("1", "Scan", "261QR0200X", "2", "CITY IMAGING LLC"),
        person("2", "Skin", "207N00000X"),
        person("3", "Remote", "2085R0202X"),
    ])
    table("kc_regence/providers.parquet", "provider_group_id BIGINT, business_name VARCHAR, tin VARCHAR, npi VARCHAR", [
        (1, "CITY IMAGING LLC", "91-0000001", "1"), (2, "SKIN DOCS", "91-0000002", "2"),
        (3, "FARAWAY HOSPITAL", "91-0000003", "3"), *[(3, "FARAWAY HOSPITAL", "91-0000003", f"9{i}") for i in range(9)],
    ])
    table("kc_regence/rates.parquet", "rate_group_id BIGINT, billing_code VARCHAR, billing_code_type VARCHAR, billing_class VARCHAR, negotiated_type VARCHAR, negotiated_rate DOUBLE, modifiers VARCHAR, service_codes VARCHAR", [
        (1, "73721", "CPT", "professional", "negotiated", 300.0, "", "11"),
        (1, "73721", "CPT", "professional", "negotiated", 60.0, "26", "11"),
        (1, "73721", "CPT", "professional", "percentage", 85.0, "", "11"),
    ])
    table("kc_regence/rate_providers.parquet", "rate_group_id BIGINT, provider_group_id BIGINT", [(1, 1), (1, 2), (1, 3)])

    book = PriceBook(tmp_path, tmp_path / "registry.parquet")
    prices = book.service_prices(BY_ID["mri_knee"])
    assert {book.clinics[org]["name"]: row for org, row in prices.items()} == {"City Imaging": {"regence": 300.0}}


def _covered(source, rows, key, kind="generic", text=""):
    medicine = next(m for m in MEDICINES if m.key == key)
    version = medicine.generic if kind == "generic" else medicine.brand
    everything = " ".join([text, *(r[0] for r in rows)]).lower()
    return short_code(look_up({"rows": rows, "text": everything}, source, medicine, kind, version))


def test_drug_lists_tell_medicines_apart():
    rows = [
        ("amlodipine besylate-benazepril hcl", "2", ""), ("amlodipine besylate oral tablet 2.5 mg, 5 mg", "1", ""),
        ("metformin hcl er oral tablet extended release 24 hour", "3", "PA"), ("metformin hcl oral tablet", "1", ""),
        ("sertraline hcl oral capsule 150 mg", "4", "PA; QL"), ("sertraline hcl oral tablet", "1", ""),
        ("OZEMPIC SUBCUTANEOUS PEN INJECTOR", "2", "PA; QL (1 pen/28 days)"), ("sildenafil citrate oral tablet 20 mg", "4", "PA"),
        ("INFUSED THING", "M", ""),
    ]
    assert _covered("regence", rows, "amlodipine") == "1", "not the combination pill"
    assert (_covered("regence", rows, "metformin"), _covered("regence", rows, "metformin_er")) == ("1", "3p")
    assert _covered("regence", rows, "sertraline") == "1", "tablet, not the capsule"
    assert _covered("regence", rows, "ozempic", "brand") == "2pq|1 pen/28 days"
    assert _covered("regence", rows, "sildenafil") == "o", "listed only at the 20 mg strength"


def test_drug_lists_only_say_no_when_sure():
    generic = [("atorvastatin calcium tab 20 mg (Lipitor)", "1", "")]
    assert _covered("regence", generic, "atorvastatin", "brand") == "-", "naming the brand beside its generic isn't coverage"
    assert _covered("regence", [], "atorvastatin", "brand", text="LIPITOR oral tablet") == "?", "mentioned, but not in a row we could read"
    assert _covered("ambetter", [("SUBOXONE", "NF", "")], "buprenorphine", "brand") == "-"


def test_drug_list_tiers_match_copays():
    row = [("sertraline hcl oral tablet", "2", "")]
    assert [_covered(s, row, "sertraline") for s in ("regence", "uhc", "molina")] == ["2", "1", "1"], "some lists start at a $0 tier"
    plans = {p["id"]: list_for(p) for p in marketplace_filings(2026)}
    assert plans["49831WA1940008"] == "premera-hsa" and plans["61836WA0050008"] == "ambetter" and plans["61836WA0050036"] == "ambetter-cascade"


def test_premera_2027_preferred_cost_sharing_and_sources():
    plans, designs = plan_rows(marketplace_filings())
    gold, bronze = (designs[key] for key in ("49831WA1940001", "49831WA1940003"))
    assert (gold["oop_max"], bronze["oop_max"]) == (7000, 9600)
    assert gold["rules"]["acupuncture"] == benefits.rule("$45")
    assert bronze["rules"]["chiro"] == benefits.rule("40%*")
    assert gold["rules"]["allergy"] == benefits.rule("30%*")
    for plan in plans:
        if plan["carrier"] == "premera":
            assert "/2027/" in plan["source"] and "Booklet" in plan["source"]
