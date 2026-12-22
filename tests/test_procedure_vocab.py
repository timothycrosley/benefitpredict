"""Tests for BenefitPredict's canonical patient-friendly procedure vocabulary."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import benefitpredict
import benefitpredict.catalog as cat
from benefitpredict.procedure_vocab import (
    VALID_CONTRAST_VALUES,
    VALID_REVIEW_STATUSES,
    VOCAB_BY_CODE,
    VOCABULARY,
    get_procedure,
    search_procedures,
)
from benefitpredict.regions.wa.king import services as king_services
from scripts import build_procedure_vocab, national_rates


def test_vocab_structure_and_no_cdt_codes():
    ids = [c.id for c in VOCABULARY]
    assert len(ids) == len(set(ids)), "Duplicate concept IDs in VOCABULARY"
    assert len(VOCABULARY) >= 200
    for concept in VOCABULARY:
        assert concept.name.strip()
        assert concept.category.strip()
        assert concept.summary.strip()
        assert concept.codes
        for code in concept.codes:
            assert not re.fullmatch(r"D\d{4}", code), f"CDT code not allowed: {code}"
            assert re.fullmatch(
                r"\d{5}|\d{4}[A-Z]|[A-CE-Z]\d{4}|MS-DRG-\d{3}", code
            ), f"Unexpected code format: {code}"
        assert ";" not in concept.name, f"Avoid technical semicolon CPT phrasing: {concept.name}"


def test_vocab_covers_all_existing_authored_catalogs():
    cat_items = [
        it
        for n in dir(cat)
        for it in (getattr(cat, n) if isinstance(getattr(cat, n), list) else [])
        if hasattr(it, "code")
    ]
    existing = (
        {it.code for it in cat_items}
        | set(national_rates.CODES)
        | {
            c
            for s in king_services.SERVICES
            for c, q in s.codes
            if len(s.codes) == 1 and q == 1
        }
    )
    missing = sorted(existing - set(VOCAB_BY_CODE))
    assert not missing, f"Existing authored codes missing from procedure_vocab: {missing}"


def test_js_module_is_in_sync_with_python_vocab():
    expected = build_procedure_vocab.render_module()
    actual = build_procedure_vocab.OUT.read_text(encoding="utf-8")
    assert actual == expected, "Run scripts/build_procedure_vocab.py to sync site/wa/king/procedure-vocab.js"


def test_pricing_groups_remain_decoupled_from_consumer_vocab():
    source = (ROOT / "scripts/wa_groups.py").read_text(encoding="utf-8")
    assert "procedure_vocab" not in source, "wa_groups.py must not depend on consumer procedure_vocab"


def test_billing_semantics_and_medical_accuracy():
    for c in VOCABULARY:
        assert c.review_status in VALID_REVIEW_STATUSES, f"invalid status: {c.id}"
        assert c.contrast in VALID_CONTRAST_VALUES, f"invalid contrast: {c.id}"
        if c.review_status in {"verified", "reviewed"}:
            assert c.review_evidence.strip(), f"{c.id} requires review_evidence for {c.review_status}"

    j0897 = get_procedure("J0897")
    assert j0897 is not None
    assert j0897.billing_unit == "per 1 mg"
    assert j0897.price_scope == "medication only"
    assert "60 mg" in j0897.caution

    c17000 = get_procedure("17000")
    assert c17000 is not None
    assert "wart" not in c17000.name.lower()
    assert all("wart" not in a.lower() for a in c17000.aliases)

    c45378 = get_procedure("45378")
    assert c45378 is not None
    assert c45378.benefit_row != "preventive"
    assert "facility" in c45378.caution.lower()

    # Automated generator validation (includes wa_scan when local deny list is available).
    errors, _ = build_procedure_vocab.validate_vocab(require_scanner=False, check_sync=True)
    assert errors == []


def test_validator_fails_closed_on_empty_dictionary_or_missing_js(tmp_path):
    empty_deny = tmp_path / "empty_deny.json"
    empty_deny.write_text("[]", encoding="utf-8")
    errors, scanned = build_procedure_vocab.validate_vocab(
        require_scanner=True, deny_path=empty_deny, check_sync=False
    )
    assert not scanned
    assert any("empty" in e for e in errors)

    missing_js = tmp_path / "does-not-exist.js"
    errors2, _ = build_procedure_vocab.validate_vocab(
        require_scanner=False, deny_path=empty_deny, check_sync=True, out_path=missing_js
    )
    assert any("missing" in e for e in errors2)


def test_python_lookup_and_consumer_search_positive_and_negative():
    assert benefitpredict.get_procedure("87880").name == "Rapid strep A test"
    assert get_procedure("470").id == "drg-joint-replacement"

    def codes_for(q: str) -> list[str]:
        return [str(r["code"]) for r in search_procedures(q)]

    strep = codes_for("strep")
    assert "87880" in strep[:3]
    assert "87651" in strep
    assert "87070" in strep
    assert "A7035" not in strep
    assert "A7036" not in strep

    flu = codes_for("flu")
    assert "87804" in flu
    assert "90686" in flu
    assert "96360" not in flu
    assert "76816" not in flu

    wart = codes_for("wart")
    assert "17110" in wart
    assert "17000" not in wart

    assert search_procedures("rapid strep")[0]["code"] == "87880"
    assert search_procedures("87880")[0]["name"] == "Rapid strep A test"

    # Natural-language lab & imaging contrast queries + primary service priority.
    assert "82306" in codes_for("vitamin d test")
    assert "73721" in codes_for("knee mri without contrast")
    assert "73721" in codes_for("mri knee no contrast")
    assert "70553" in codes_for("brain mri with contrast")
    assert codes_for("cpap")[0] == "E0601"

    # Negative contrast compatibility assertions.
    assert "73721" not in codes_for("knee mri with contrast")
    assert "71250" not in codes_for("chest ct with contrast")
    assert "71260" in codes_for("chest ct with contrast")
    assert "70551" not in codes_for("brain mri with contrast")
    assert "70553" not in codes_for("brain mri without contrast")
    assert "70551" in codes_for("brain mri without contrast")
    assert "70553" in codes_for("brain mri with and without contrast")
    assert "70553" in codes_for("Brain MRI (with & without contrast)")

    # Every active vocabulary concept must rank #1 when searching its own display name.
    for concept in VOCABULARY:
        if concept.review_status == "excluded":
            continue
        hits = search_procedures(concept.name)
        assert hits and hits[0]["id"] == concept.id, (
            f"Concept {concept.id} ({concept.name!r}) did not rank #1 when searching its own display name (got {hits[0]['id'] if hits else None})"
        )

    # Typo fallback still recovers misspelled queries when direct hits are absent.
    assert "45378" in codes_for("colonsocopy")
    assert "77067" in codes_for("mamogram")

    checks = [
        ("blood sugar", "83036"),
        ("cholesterol", "80061"),
        ("thyroid", "84443"),
        ("iron levels", "82728"),
        ("pregnancy test", "81025"),
        ("uti", "81001"),
        ("broken wrist", "73110"),
        ("knee mri", "73721"),
        ("heart ultrasound", "93306"),
        ("sleep study", "95810"),
        ("allergy shots", "95115"),
        ("physical therapy", "97161"),
        ("skin biopsy", "11102"),
    ]
    for query, code in checks:
        top3 = codes_for(query)[:3]
        assert code in top3, f"Expected {code} in top 3 for {query!r}, got {top3}"
