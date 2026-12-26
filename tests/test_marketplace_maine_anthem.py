from scripts.marketplace_maine_anthem import twin


def test_twin_label_is_not_an_exchange_variant():
    parent = "Anthem Bronze Tiered 8000 HSA, Off MP Twin"
    assert twin(parent, "Anthem Bronze X Tiered 8000 HSA")
    assert not twin(parent, parent)
    assert not twin(parent, "Anthem Bronze X Tiered 8000")
    assert not twin(parent, "Anthem Bronze X Tiered 7000 HSA")
