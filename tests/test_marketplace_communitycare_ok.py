from scripts.marketplace_communitycare_ok import reason


def test_exact_title_is_insufficient_for_generic_hmo_schedule():
    assert (
        reason("98905OK0130024", "OKN001", "Gold", {"Gold"}) == "generic network only"
    )
    assert (
        reason("98905OK0130024", "OKN001", "Gold", {"Gold", "Other"})
        == "issuer feed marketing name conflict"
    )


def test_dpc_and_spelling_holds_override_titles():
    assert (
        reason("98905OK0350001", "OKN004", "Gold", {"Gold"}) == "DPC terms unverified"
    )
    assert (
        reason("98905OK0340005", "OKN002", "Gold", {"Gold"})
        == "issuer spelling conflict"
    )
