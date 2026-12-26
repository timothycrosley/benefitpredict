import json

import duckdb
import pytest

from scripts.marketplace_oscar_tx import listings, plans, settings
from scripts.marketplace_uhc_il_closure import at_site


def test_street_number_and_zip_are_exact():
    assert at_site("3 ERIE CT STE L700", "OAK PARK", "IL", "60302")
    assert not at_site("1 ERIE CT", "OAK PARK", "IL", "60302")
    assert not at_site("3 ERIE CT", "OAK PARK", "IL", "60304")


def test_pos_pairs_reject_conflicting_amounts():
    with duckdb.connect(config={"threads": 1}) as d:
        d.execute("""create table rates as select i rate_group_id,'99213' billing_code,'HCPCS' billing_code_type,
            'professional' billing_class,'negotiated' negotiated_type,'ffs' negotiation_arrangement,
            'both' setting,'' modifiers,'11,20' service_codes,56.0::double negotiated_rate,
            '2027-01-01' expiration_date from range(4) t(i);
            insert into rates select * replace('21,22' as service_codes,90 as negotiated_rate) from rates;
            update rates set service_codes='11,22' where rate_group_id=1 and negotiated_rate=90;
            update rates set service_codes='11,20' where rate_group_id=2;
            update rates set modifiers='26' where rate_group_id=3 and negotiated_rate=90""")
        settings(d)
        assert d.execute(
            "select rate_group_id,cents from applicable where role='primary'"
        ).fetchall() == [(0, 5600)]


def test_directory_subset_is_not_extended_to_other_plans(tmp_path):
    p = {
        "plan_id": "20069TX0100005",
        "plan_id_type": "HIOS-PLAN-ID",
        "years": [2027],
        "network_tier": "PREFERRED",
    }
    other = {**p, "plan_id": "20069TX0100006", "years": [2026]}
    current = {
        **p,
        "marketing_name": "Bronze",
        "network": [{"network_tier": "PREFERRED"}],
    }
    assert plans([current], "20069TX010") == {p["plan_id"]: "Bronze"}
    with pytest.raises(ValueError, match="Plan conflict"):
        plans([current, current], "20069TX010")
    data = {
        "npi": "1000000001",
        "type": "INDIVIDUAL",
        "plans": [p, other],
        "last_updated_on": "2026-12-01",
        "addresses": [{"state": "TX", "city": "Austin", "zip": "78701"}],
    }
    path = tmp_path / "directory.json"
    path.write_text(json.dumps([data]))
    with duckdb.connect(config={"threads": 1}) as d:
        d.execute("""create table registered as select '1000000001' npi,'1' kind,'TX' state,'Austin' city,'78701' postal;
           create table sought as select npi from registered;
           create table catalog as select '20069TX0100005' plan_id union select '20069TX0100006'""")
        listings(d, path)
        assert d.execute("select plan_id from directory").fetchall() == [
            (p["plan_id"],)
        ]


def test_distinct_product_routes_are_not_conflated(monkeypatch, tmp_path):
    import hashlib
    from compression import zstd

    from scripts import marketplace_oscar_tx_expand as m

    def row(tag, product):
        plan = {
            "plan_id": product,
            "plan_id_type": "hios",
            "issuer_name": m.ISSUER["FL"],
            "plan_market_type": "individual",
            "plan_name": m.NETWORKS[tag][0],
        }
        return {
            "reporting_plans": [plan],
            "in_network_files": [
                {"location": m.BASE + "20261201-oscar-" + tag[2:] + "-in-network.json"}
            ],
        }

    raw = json.dumps(
        {
            "reporting_entity_name": "oscar",
            "last_updated_on": "2026-12-01",
            "reporting_structure": [
                row("FL066", "21525FL001"),
                row("FL066", "21525FL002"),
                row("FL070", "21525FL001"),
            ],
        }
    ).encode()
    path = tmp_path / "index.zst"
    path.write_bytes(zstd.compress(raw))
    monkeypatch.setattr(m, "blob", lambda _: path)
    monkeypatch.setattr(m, "INDEX", hashlib.sha256(raw).hexdigest())
    assert m.route("FL066")[1] == ["21525FL001"]
    assert m.route("FL070")[1] == []


def test_virginia_single_product_schedule():
    from scripts.marketplace_oscar_tx_virginia import HEADER, URL, route

    identity = {
        "plan_id": "25922VA001",
        "plan_name": HEADER,
        "issuer_name": "Oscar Insurance Company",
        "plan_market_type": "individual",
        "plan_id_type": "hios",
    }
    files = [{"location": URL}]
    idx = {
        "reporting_entity_name": "oscar",
        "last_updated_on": "2026-12-01",
        "reporting_structure": [
            {"reporting_plans": [identity], "in_network_files": files}
        ],
    }
    route(idx)
    files.append({"location": URL.replace("027", "045")})
    with pytest.raises(ValueError, match="Mixed Oscar schedule"):
        route(idx)


def test_illinois_choice_and_select_routes_never_swap():
    from scripts.marketplace_oscar_tx_illinois import check_route

    p = {
        "plan_name": "Individual Illinois Choice",
        "plan_id": "11574IL001",
        "plan_id_type": "hios",
        "issuer_name": "Oscar Health Plan, Inc.",
        "plan_market_type": "individual",
    }
    url = "https://example.test/negotiated_rates/056"
    index = {
        "reporting_entity_name": "oscar",
        "last_updated_on": "2026-12-01",
        "reporting_structure": [
            {"reporting_plans": [p], "in_network_files": [{"location": url}]}
        ],
    }
    check_route(index, "11574IL001", p["plan_name"], url)
    with pytest.raises(ValueError, match="Wrong Oscar schedule"):
        check_route(index, "11574IL001", "Individual Illinois Select", url)
    with pytest.raises(ValueError, match="Ambiguous schedule"):
        check_route(index, "11574IL001", p["plan_name"], url.replace("056", "042"))
