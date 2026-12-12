from benefitpredict.regions.wa.king.druglists import MEDICINES, list_pdf, list_version, look_up, short_code


def test_prevention_exceptions():
    drug = next(m for m in MEDICINES if any(id_ == "rx_pravastatin" for id_, _, _ in m.versions()))

    def rule(note):
        data = {"text": "", "rows": [("pravastatin sodium", "2", note)]}
        return short_code(look_up(data, "uhc", drug, "generic", drug.generic))

    assert rule("$0 Copay for members between ages 40 to 75 years .") == "1||40-75"
    assert rule("$0 Copay for members between ages 40 to 75 years once provider confirms risk") == "1||verify"
    assert rule("QL (1 EA daily); PREV for ages 40-75") == "1q|1 EA daily|40-75"
    assert rule("$0 Copay if used to prepare for a preventive colonoscopy") == "1||verify"
    assert rule("$0; QL") == "0q"
    assert rule("PA; AGE (Min 15 Years)") == "1pa"


def test_version_labels_and_placeholder_cache(tmp_path):
    assert list_pdf(tmp_path, "molina", 2027).name != "molina_2027.pdf"
    assert list_version("current as of 10/01/2026", 2027) == "as of 10/01/2026"
    assert list_version("effective 01/2027", 2027) == "effective 01/2027"
    assert list_version("copyright 2026", 2027) == "2027 edition"
