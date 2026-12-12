import json
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


def script(name):
    spec = spec_from_file_location(name, Path(__file__).parents[1] / "scripts" / f"{name}.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rx = script("rx_identity")
meps = script("meps")


def test_ndc_billing_padding_never_guesses_missing_separator():
    assert rx.ndc11("1234-5678-90") == "01234567890"
    assert rx.ndc11("12345-678-90") == "12345067890"
    assert rx.ndc11("12345-6789-0") == "12345678900"
    assert rx.ndc11("1234567890") is None
    assert rx.ndc11("abcde-6789-0") is None


def test_package_quantity_matches_the_unit_and_nested_count():
    medication = next(m for m in rx.MEDICINES if m.key == "mounjaro")
    package = {"unit": "ML", "package": "4 SYRINGE in 1 CARTON (0002-1495-80) / .5 mL in 1 SYRINGE"}
    assert rx.package_check(medication, package) == "exact"
    assert package["packageQuantity"] == 2
    assert rx.package_check(medication, dict(package, unit="GM")) == "review"
    assert rx.package_check(medication, dict(package, package="3 mL in 1 VIAL")) == "review"


def test_equivalence_requires_agreement_on_all_product_keys():
    medicine = next(m for m in rx.MEDICINES if m.key == "atorvastatin")
    generic = dict(application="ANDA1", concept="atorvastatin 20 MG Oral Tablet")
    brand = dict(application="NDA2", concept="atorvastatin 20 MG Oral Tablet [Lipitor]")
    row = {"DF;Route": "TABLET;ORAL", "Ingredient": "ATORVASTATIN CALCIUM", "Strength": "EQ 20MG BASE", "TE_Code": "AB"}

    def match(other):
        return rx.match_pair(medicine, generic, brand, {"ANDA1": [row], "NDA2": [other]})

    assert match(row)["code"] == "AB"
    for field, mismatch in zip(row, ["TABLET;SUBLINGUAL", "OTHER", "10MG", "AB2"]):
        assert match(row | {field: mismatch}) is None
    brand.update(concept="atorvastatin 10 MG Oral Tablet [Lipitor]")
    assert match(row) is None


def test_identity_snapshot_is_symmetric_and_scoped_to_catalog():
    catalog = {d["id"]: d for d in json.loads((rx.DATA / "services.json").read_text())["drugs"]}
    drugs = json.loads((rx.DATA / "rx-identity.json").read_text())["drugs"]
    assert len(drugs) >= 180
    for key, record in drugs.items():
        assert key in catalog
        assert rx.ndc11(record["ndc"]) and record["surveyed"] >= record["matched"] > 0
        if twin := record.get("equivalent"):
            assert catalog[key]["twin"] == twin
            assert drugs[twin]["equivalent"] == key
            assert record["orange"] == drugs[twin]["orange"]
            assert record["check"] == "count" and record["orange"]["code"].startswith("A")


def test_meps_de_duplicates_linked_events_and_excludes_other_specialties():
    person, condition, event = b"p" * 10, b"c" * 13, b"e" * 16
    dx = b" " * 10 + person + b"  " + condition + b" " * 19 + b"I10" + b" " * 35 + b"0000001.00000"
    link = person + condition + event + b" " * 29 + b"1"
    visit = b" " * 10 + person + event + b" " * 25 + b"0106"
    cohort = meps.aggregate([dx], [link] * 2, [visit] * 2, minimum=1)["cohorts"][0]
    assert cohort["n"] == cohort["median"] == 1
    assert not meps.aggregate([dx], [link], [visit[:-2] + b"03"], minimum=1)["cohorts"]
    assert not meps.aggregate([dx], [link], [visit])["cohorts"]
    assert meps.percentile([(1, 2.5), (2, 0.5), (3, 1.5)], 0.5) == 1
    assert meps.percentile([(1, 2.5), (2, 0.5), (3, 1.5)], 0.75) == 3
