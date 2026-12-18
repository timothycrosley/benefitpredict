from scripts.strict_network import NetworkIndex


def test_complete_label():
    data = NetworkIndex(
        {1: "index"},
        {"f": "one"},
        [(1, [("10000FL001", "Blue Care", "")], [("f", "")])],
    )
    for label in ("Blue", "Blue Care Plus", "BlueCare", ""):
        assert data.resolve("10000FL0010001", label, ["index"])[0] is None
    assert data.resolve("10000FL0010001", " blue  CARE ", ["index"])[0] == {"one"}
    assert data.resolve("10000FL0020001", "Blue Care", ["index"])[0] is None


def test_file_set_tie():
    data = NetworkIndex(
        {1: "index"},
        {"a": "one", "b": "two"},
        [(1, [("10000FL001", "Blue", "")], [(k, "")]) for k in "ab"],
    )
    assert data.resolve("10000FL0010001", "Blue", ["index"])[0] is None


def test_directory_disambiguates_and_conflicting_evidence_fails():
    toc = "https://hioscar-cms-tic-us-east-1.s3.amazonaws.com/oscar/index"
    rates = {
        n: f"https://hioscar-cms-tic-us-east-1.s3.amazonaws.com/negotiated_rates/20261201-oscar-{n}-in-network.json"
        for n in ("041", "072")
    }
    data = NetworkIndex(
        {1: toc},
        rates,
        [
            (1, [("45819IA001", name, "")], [(k, "")])
            for k, name in zip(rates, ["Individual Iowa", "Individual Iowa Broad"])
        ],
    )

    def query(name, key):
        return data.resolve(
            "45819IA0010036",
            name,
            [toc],
            "https://www.hioscar.com/search/?networkId=" + key,
        )[0]

    assert query("Individual Iowa", "041") == {rates["041"]}
    assert query("Individual Iowa", "072") is None
    assert query("Individual Iowa Other", "072") == {rates["072"]}
    assert query("Individual Iowa Other", "07") is None


def test_marketplace_component():
    from scripts.strict_network import marketplace_component

    pid = "19898FL0340072"
    for tail in ("", "01", "-01", "06"):
        assert marketplace_component(pid + tail) == pid
    for tail in ("00", "-00", "-99", "014", "-0"):
        assert marketplace_component(pid + tail) is None


def test_recovery():
    from scripts.strict_network import recovery_rule

    assert recovery_rule({"1": "Med"}, "1", []) == "single-network"
    names = {"1": "MyBlue Health", "2": "MyBlue Health Plus"}
    assert recovery_rule(names, "1", ["my-blue HEALTH network"]) == "normalized unique"
    assert recovery_rule(names, "1", ["MyBlue"]) is None
    assert recovery_rule(names, "1", ["MyBlue Health Plus"]) is None
    assert recovery_rule({"1": "Blue", "2": "Blue Network"}, "1", ["Blue"]) is None
