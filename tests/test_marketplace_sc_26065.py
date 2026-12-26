from scripts.marketplace_sc_26065 import classify


def test_prior_and_role_gates():
    assert classify("49505", {"49505"}) == "prior"
    assert classify("36415", set()) == "review clinical role"
    assert classify("80048", set()) == "setting"
    assert classify("45380", set()) == "role"
