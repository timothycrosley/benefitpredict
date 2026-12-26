from scripts.marketplace_cash import charges


def line(cash="12.34", modifier="", code="10004"):
    row = [""] * 27
    row[1:14] = [
        "7611000401",
        "CDM",
        "761",
        "RC",
        code,
        "HCPCS",
        "facility",
        "both",
        "",
        "",
        modifier,
        "24.00",
        cash,
    ]
    return row


def test_cash_preserves_context():
    assert charges([line(), line(), line("1.10", "TC")]) == [
        ("10004", "", "761", "7611000401", 1234),
        ("10004", "TC", "761", "7611000401", 110),
    ]


def test_cash_no_conflicts_or_mixed_terms():
    assert not charges([line(), line("11.00")])
    assert not charges([line(code="D1111"), line("25"), line("0"), line("2.214")])
    for i, value in [
        (7, "professional"),
        (8, "inpatient"),
        (14, "payer"),
        (18, "algorithm"),
        (26, "conditional"),
    ]:
        row = line()
        row[i] = value
        assert not charges([row])


def test_repeated_payer_cash_requires_unanimous_price_and_scope():
    from scripts.marketplace_cash import repeated_cash

    def record(payer, cash="12.34", setting="both", code="10004"):
        row = [""] * 24
        row[1:5] = [code, "HCPCS", "761", "RC"]
        row[8:12] = [setting, "24.00", cash, payer]
        return row

    assert repeated_cash([record("A"), record("B")]) == [
        ("10004", "", "761", "", 1234, "both")
    ]
    assert not repeated_cash([record("A", code="D1111")])
    for invalid in (
        record("B", ""),
        record("B", "25.00"),
        record("B", "11.00"),
        record("B", setting="outpatient"),
    ):
        assert not repeated_cash([record("A"), invalid])
