from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path

import pytest

spec = spec_from_file_location("regence_or", Path(__file__).parents[1] / "scripts" / "wa_regence_or.py")
ro = module_from_spec(spec)
spec.loader.exec_module(ro)


from benefitpredict.regions.wa import wa_data_root


def sample():
    plans = json.loads((wa_data_root() / "clark/data/plans.json").read_text())["2026"]["plans"]
    index = {"reporting_structure": []}
    for network, codes in ro.NETWORKS.items():
        group = [p for p in plans if p["carrier"] == "regence_or" and network in p["name"]]
        assert len(group) == 5
        assert all(p.get("net", p["carrier"]) == ("regence_or_legacy" if network == "Legacy" else "regence_or")
                   for p in group)
        index["reporting_structure"].append({
            "reporting_plans": [{"plan_id_type": "hios", "plan_id": p["id"], "plan_name": p["name"],
                                 "plan_market_type": "individual"} for p in group],
            "in_network_files": [{"description": f"Oregon - {network} (IZ)",
                                  "location": f"https://tic-mrf.regence.com/mrf/current/2026-12-01_{code}_NonRLRX_in-network-rates.json.gz"}
                                 for code in (*codes, "RTMEDC", "UTCN")],
        })
    return index, plans


def test_clark_network_match():
    index, plans = sample()
    matched = ro.select_files(index, plans)
    assert {k: v.split("_")[1] for k, v in matched.items()} == {
        "wa_regence_or": "ORCN", "wa_regence_or_wrcn": "WRCN", "wa_regence_or_legacy": "OLHP",
    }


@pytest.mark.parametrize("missing", ["reporting_plans", "in_network_files"])
def test_clark_network_rejects_missing_product_or_local_file(missing):
    index, plans = sample()
    index["reporting_structure"][0][missing].pop(0)
    with pytest.raises(ValueError):
        ro.select_files(index, plans)
