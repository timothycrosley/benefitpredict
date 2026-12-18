"""Exercise built wheels in isolated environments without touching the user's install."""
from pathlib import Path
import subprocess
import tempfile
import unittest

BUILD = Path(__file__).resolve().parents[1] / "build/python-rates"


@unittest.skipUnless(BUILD.exists(), "built wheels not present in checkout")
class WheelTests(unittest.TestCase):
    def install_and_run(self, extra, script):
        directory = BUILD / ("wheels" if extra else "nationwide")
        requirement = f"benefitpredict-rates[{extra}]" if extra else "benefitpredict-rates"
        with tempfile.TemporaryDirectory(dir=BUILD) as folder:
            subprocess.run(["uv", "venv", "--offline", "--no-cache", folder], check=True)
            python = Path(folder) / "bin/python"
            subprocess.run(["uv", "pip", "install", "--python", python, "--no-cache",
                            "--no-index", "--find-links", directory, requirement], check=True)
            subprocess.run([python, "-I", "-c", script], check=True)

    def test_one_state(self):
        self.install_and_run("fl", """
from benefitpredict_rates import counties, group_rates, installed_states, rates
assert installed_states() == ("FL",)
try:
    counties("WA")
except ModuleNotFoundError as error:
    assert "[wa]" in str(error)
else:
    raise AssertionError("Unexpected Washington data")
for state, fips in [("XX", None), ("FL", "53033")]:
    try:
        list(rates(state, fips=fips))
    except ValueError:
        pass
    else:
        raise AssertionError("Invalid geography accepted")
query = dict(state="fl", fips="12086", code="99213", carrier="ambetter")
rate, = rates(**query)
assert (rate.median, rate.count, rate.low, rate.high) == (101.79, 1357, 98.26, 101.79)
assert rate.kind == "negotiated" and "49004FL001" in rate.metadata["products"]
assert any(g.amount == 101.79 and g.name == "A & F Medical Services"
           for g in group_rates(**query))
""")

    def test_all(self):
        script = """
from benefitpredict_rates import STATES, counties, installed_states, rates, group_rates
assert installed_states() == STATES and len(STATES) == 51
for state in STATES:
    assert counties(state)
    assert next(rates(state, include_other=True)).state == state
    for group in group_rates(state, "99213", include_other=True):
        assert group.amount > 0 and group.state == state
assert counties("WA")["53033"] == "King County"
assert len(counties("wa")) == 39
rows = list(rates("WA", fips="53033", code="99213", carrier="Ambetter"))
pcp, = [r for r in rows if r.metadata["service_id"] == "pcp"]
assert pcp.median == 107.88 and pcp.count == 388 and pcp.kind == "wa_local"
assert all(r.count > 0 for r in rates("WA", include_other=True))
assert any(g.name == "UW Physicians (UW Medicine)" and g.amount == 159.82
           for g in group_rates("WA", "99213", carrier="CHPW", fips="53033"))
for state, kind in [("CT", "fee_schedule"), ("DE", "derived")]:
    assert not list(rates(state))
    assert not list(group_rates(state, "99213"))
    assert {r.kind for r in rates(state, include_other=True)} == {kind}
assert counties("AL")["01001"] == "Autauga County"
"""
        self.install_and_run(None, script)
        self.install_and_run("all", script)


if __name__ == "__main__":
    unittest.main()
