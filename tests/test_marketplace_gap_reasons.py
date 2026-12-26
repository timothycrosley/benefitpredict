import csv

import duckdb
import pytest

from scripts.marketplace_handoff import AREAS, checked
from scripts.marketplace_missing_rules import SITES, unhandled
from scripts.marketplace_service_index import export_gaps


def test_missing_service_rule_is_separate_from_no_evidence(tmp_path):
    assert unhandled() == set(SITES)
    with duckdb.connect(config={"threads": 1}) as d:
        d.execute("""create table gaps as select 'MO' as state, 'nonmetro' as area,
           code, n as missing, 0 as direct_negotiated, 0 as direct,
           0 as inferred_product, 0 as admissions, 1 as priced, 0 as missing_proxy, 1 as total_proxy
           from (values ('99283', 2),('99213', 1),('10060',0)) t(code,n)""")
        export_gaps(d, tmp_path)
    with (tmp_path / "service-gaps.csv").open() as f:
        assert [(r["code"], r["gap_reason"]) for r in csv.DictReader(f)] == [
            ("99283", "missing_role_and_place_rule"),
            ("99213", "insufficient_local_evidence"),
            ("10060", ""),
        ]


def test_refuse_unpinned_preliminary_area(tmp_path):
    (tmp_path / "manifest.json").write_text("{}")
    with pytest.raises(ValueError, match="Preliminary package"):
        checked(tmp_path, AREAS)


def test_service_gap_reader(tmp_path):
    import hashlib
    import json

    from benefitpredict import Dataset

    data = tmp_path / "service-gaps.csv"
    data.write_text(
        "state,area,code,missing,missing_proxy,gap_reason\n"
        "FL,metro,00123,4,11.5,insufficient_local_evidence\n"
        "FL,nonmetro,00123,1,0,insufficient_local_evidence\n"
        "TX,metro,00123,1,30,insufficient_local_evidence\n"
    )
    (tmp_path / "FL").mkdir()
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {"service_index": {"gaps": hashlib.sha256(data.read_bytes()).hexdigest()}}
        )
    )
    market = Dataset(tmp_path / "FL")
    (row,) = market.service_gaps(code="00123", area="metro")
    assert row["code"] == "00123" and row["missing"] == 4
    assert len(list(market.service_gaps())) == 2
    with pytest.raises(ValueError, match="metro"):
        list(market.service_gaps(area="city"))
    data.write_text("changed")
    with pytest.raises(ValueError, match="checksum"):
        list(market.service_gaps())


def test_zip_proxy_never_infers_same_area_travel(tmp_path):
    import hashlib
    import json

    from benefitpredict import Dataset

    folder = tmp_path / "IN"
    folder.mkdir()
    file = folder / "zip-distance.json"
    file.write_text(
        json.dumps(
            {
                "method": "Census",
                "scope": "fee",
                "counties": {
                    "18003": {
                        "origins": {"46704": 4.4, "46804": None},
                        "destination": "46804",
                        "plans": {"p": ["99213"]},
                    }
                },
            }
        )
    )
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                "service_index": {
                    "zip_distance": {
                        "IN": hashlib.sha256(file.read_bytes()).hexdigest()
                    }
                }
            }
        )
    )

    def read(**kwargs):
        return next(Dataset(folder).service_zip_distances(**kwargs), None)

    key = {"county": "18003", "plan_id": "p", "code": "99213"}
    assert read(**key, origin_zip="46804")["reference_miles"] is None
    assert read(**key, origin_zip="46704")["reference_miles"] == 4.4
    assert read(**key, origin_zip="46077") is None
    assert read(**(key | {"code": "99214"}), origin_zip="46704") is None
    with pytest.raises(ValueError):
        read(**key, origin_zip="4670")
    file.write_text("{}")
    with pytest.raises(ValueError, match="checksum"):
        read(**key, origin_zip="46704")


def test_pharmacy_evidence_scope(tmp_path):
    import hashlib
    import json

    from benefitpredict import Dataset

    area = tmp_path / "GA"
    area.mkdir()
    report = {
        "year": 2027,
        "plans": ["A"],
        "tier": "PREFERRED",
        "source": "issuer",
        "updated": "2026-12-12",
        "retrieved": None,
        "scope": "directory",
        "sha": "pin",
    }
    files = {
        "retail": (
            "retail.json",
            {"sites": {"1": ["Shop", "Street", "City", "30012"]}, "report": report},
        ),
        "tier_designs": (
            "tier-designs.json",
            {
                "plans": {"A": {"variant": "A-01", "tiers": 4, "counties": ["13001"]}},
                "scope": "design",
                "channels": ["retail"],
            },
        ),
    }
    manifest = {}
    for k, (filename, content) in files.items():
        path = area / filename
        path.write_text(json.dumps(content))
        manifest[k] = {"GA": hashlib.sha256(path.read_bytes()).hexdigest()}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    ds = Dataset(area)
    (row,) = ds.retail_pharmacies(plan_id="A", postal="30012")
    assert row["retrieved"] is None and row["npi"] == "1"
    assert not list(ds.retail_pharmacies(plan_id="A-01"))
    assert not list(ds.retail_pharmacies(plan_id="A", postal="12345"))
    with pytest.raises(ValueError):
        list(ds.retail_pharmacies(plan_id="A", postal="123"))
    assert ds.pharmacy_design(variant="A-01", county="13001")["tiers"] == 4
    assert ds.pharmacy_design(variant="A-01", county="13003") is None
    assert ds.pharmacy_design(variant="A-05", county="13001") is None
    for filename, _ in files.values():
        (area / filename).write_text("{}")
    with pytest.raises(ValueError, match="checksum"):
        list(ds.retail_pharmacies(plan_id="A"))
    with pytest.raises(ValueError, match="checksum"):
        ds.pharmacy_design(variant="A-01", county="13001")


def test_group_market_exclusion_needs_all_routes():
    from scripts.marketplace_market_scope import group_only

    pid = "19898FL0340001"
    plan = {"plan_id": pid + "01", "plan_market_type": "group", "plan_id_type": "hios"}
    group = {"reporting_plans": [plan], "in_network_files": [{"location": "A"}]}
    assert group_only([group], {pid}, "A") == 1
    with pytest.raises(ValueError, match="Incomplete"):
        group_only([group], {pid, "other"}, "A")
    with pytest.raises(ValueError, match="Different"):
        group_only([group], {pid}, "B")
    group["reporting_plans"].append({**plan, "plan_market_type": "individual"})
    with pytest.raises(ValueError, match="Mixed"):
        group_only([group], {pid}, "A")
