"""Keep plan, provider and setting evidence together during monthly refreshes."""

import json
import subprocess
from pathlib import Path

import duckdb
import pytest

from benefitpredict.warehouse import find_ingest_binary, run_rust_ingest


@pytest.fixture
def market(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    import national_market_rates

    return national_market_rates


def test_network_check_is_opt_in(tmp_path):
    try:
        find_ingest_binary()
    except FileNotFoundError:
        pytest.skip("Build the Rust rate reader to test network validation")
    path = tmp_path / "mrf.json"
    path.write_text(
        json.dumps(
            {
                "provider_references": [
                    {
                        "provider_group_id": i,
                        "network_name": [name],
                        "provider_groups": [{"npi": [1234567890]}],
                    }
                    for i, name in enumerate(["First", "Second"])
                ]
            }
        )
    )
    assert run_rust_ingest(path, tmp_path / "all")["provider_rows"] == 2
    with pytest.raises(subprocess.CalledProcessError) as rejected:
        run_rust_ingest(path, tmp_path / "one", expected_network="First")
    assert "unexpected provider network" in rejected.value.stderr
    data = json.loads(path.read_bytes())
    data["provider_references"][0]["network_name"].append("Shared")
    path.write_text(json.dumps(data))
    assert (
        run_rust_ingest(
            path, tmp_path / "shared", expected_network="Shared", filter_network=True
        )["provider_rows"]
        == 1
    )


def test_oscar_same_product_multiple_networks(market):
    def entry(name, number):
        return {
            "reporting_plans": [
                {
                    "plan_market_type": "individual",
                    "plan_id_type": "hios",
                    "plan_id": "45819IA001",
                    "plan_name": name,
                }
            ],
            "in_network_files": [
                {
                    "location": market.OSCAR
                    + f"negotiated_rates/20261201/oscar/20261201-oscar-{number}-in-network.json"
                }
            ],
        }

    index = {
        "reporting_entity_name": "oscar",
        "last_updated_on": "2026-12-01",
        "reporting_structure": [
            entry("Individual Iowa", "041"),
            entry("Individual Iowa Broad", "072"),
        ],
    }
    assert len(market.schedules(index, "2026-12-01", True)) == 2
    index["reporting_structure"].append(entry("Individual Iowa", "072"))
    with pytest.raises(ValueError, match="Ambiguous network"):
        market.schedules(index, "2026-12-01", True)


def test_match_only_valid_professional_service_codes(market):
    from national_rates import rate_filter

    rows = duckdb.sql(f"""
        SELECT id FROM (VALUES
            (1,'HCPCS','99213','CSTM-00',''),
            (2,'CPT','99213','CSTM-00','TC'),
            (3,'CPT','99213','21',''),
            (4,'CPT','99213','11',''),
            (5,'HCPCS','E0601','CSTM-00','RR'),
            (6,'HCPCS','E0601','CSTM-00','NU'),
            (7,'CPT','99213','111','')
        ) AS codes(id,billing_code_type,billing_code,service_codes,modifiers),
        LATERAL (SELECT string_split(service_codes,',') AS places)
        WHERE {rate_filter(kaiser=True, universal=True)} ORDER BY id
    """).fetchall()
    assert rows == [(1,), (4,), (5,)]


def test_compact_preserves_group_location_and_contact(market):
    raw = {
        "rows": [["A", "X", "12345", 0], ["B", "Y", "12346", 0]],
        "schedules": [{"99213": 14500, "90837": 21100}],
        "contacts": {"1": ["1 Main St", "5552340000"]},
        "related": {"Primary care": [1]},
    }
    result = market.compact(raw)
    assert result["rows"] == [["B", "Y", "12346", 0]]
    assert result["schedules"] == [{"99213": 14500}]
    assert result["contacts"] == {"0": raw["contacts"]["1"]}
    assert market.compact(result) == result


def test_anthem_uses_complete_files_and_medical_network(market):
    from national_anthem_rates import links, matched_ids, plan_match

    code = "NH_HXABMED0000"
    plan = {
        "plan_market_type": "individual",
        "plan_id_type": "HIOS",
        "plan_id": "96751NH0010001",
        "issuer_name": "Anthem Inc",
    }
    files = [
        {"location": u, "description": "In-Network Negotiated Rates Files"}
        for u in links(code)
    ]
    entry = {"reporting_plans": [plan], "in_network_files": files}
    assert matched_ids([entry])[code] == {plan["plan_id"]}
    files.pop()
    assert not matched_ids([entry])
    p = {
        "id": plan["plan_id"],
        "type": "HMO",
        "network": "Pathway X Enhanced and Rx Choice Tiered Network",
    }
    assert plan_match(p, code)
    assert not plan_match({**p, "network": "Pathway X"}, code)
    assert not plan_match({**p, "type": "PPO"}, code)


def test_partner_files_reject_conflicting_individual_networks(market):
    from national_partner_rates import ENTITY, HP, partner_files

    month = "2026-12-01"

    def entry(label):
        plan = {
            "plan_id": "20173WI0010001",
            "plan_market_type": "individual",
            "plan_id_type": "hios",
            "issuer_name": "HealthPartners",
        }
        link = HP + month + "_HealthPartners_" + label + "_in-network-rates.zip"
        return {
            "reporting_plans": [plan],
            "in_network_files": [{"description": "In-Network file", "location": link}],
        }

    index = {
        "reporting_entity_name": ENTITY,
        "last_updated_on": month,
        "reporting_structure": [entry("NE-WI-Select")],
    }
    assert len(partner_files(index, month)) == 1
    index["reporting_structure"].append(entry("NE-WI-Focused%2BOak"))
    with pytest.raises(ValueError, match="Multiple networks"):
        partner_files(index, month)


def test_issuer_scoped_oscar_renames(tmp_path, market):
    from zipfile import ZipFile

    header = "BusinessYear,StateCode,IssuerId,NetworkName,NetworkURL,MarketCoverage,DentalOnlyPlan\n"
    url = "https://www.hioscar.com/search/?networkId=063&year=2027"
    with ZipFile(tmp_path / "network-puf.zip", "w") as z:
        z.writestr(
            "network-puf.csv",
            header + f"2027,OH,12345,Another issuer,{url},Individual,No\n",
        )
    (tmp_path / "ga").mkdir()
    (tmp_path / "ga/NTWRK.csv").write_text(
        header + f"2027,GA,58081,Guided Care,{url},Individual,No\n"
    )
    assert market.oscar_labels(tmp_path) == {
        ("GA", "58081", "063"): "Guided Care",
        ("OH", "12345", "063"): "Another issuer",
    }


def test_avera_requires_exchange_area_and_public_file(market):
    from national_avera_rates import ENTITY, PAGE, schedules

    month = "2026-12-01"
    rows = []
    links = []
    for name, state in [
        ("ConnectPlus", "SD"),
        ("ConnectPlus", "IA"),
        ("DirectConnect", "SD"),
    ]:
        plan = {
            "plan_name": "Avera Health Plans: Individual On Exchange",
            "plan_market_type": "individual",
            "issuer_name": "Avera Health Plans",
            "plan_sponsor_name": f"On Exchange {name} $2000 {state} RA3",
        }
        url = (
            PAGE
            + "InNetwork/"
            + month
            + "_Avera-Health-Plans_"
            + name
            + "_in-network-rates.json"
        )
        links.append(f'href="{url}"')
        rows.append(
            {
                "reporting_plans": [plan],
                "in_network_files": [
                    {
                        "description": "in-network file",
                        "location": url.replace("/InNetwork/", "/Avera/InNetwork/"),
                    }
                ],
            }
        )
    index = {
        "reporting_entity_name": ENTITY,
        "last_updated_on": month,
        "reporting_structure": rows,
    }
    page = " ".join(links)
    files, areas = schedules(index, month, page)
    assert set(files) == {"ConnectPlus", "DirectConnect"}
    assert areas["IA", "ConnectPlus"] == {"3"}
    with pytest.raises(ValueError, match="Unlisted"):
        schedules(index, month, links[0])
    rows[0]["reporting_plans"][0]["plan_name"] = (
        "Avera Health Plans: Individual Off Exchange"
    )
    with pytest.raises(ValueError, match="Missing"):
        schedules(index, month, page)


def test_hospital_commercial_references(market):
    import national_hospital_rates as hospital

    base = ("73721", "outpatient", "facility", "MVP", "Commercial")
    prices = hospital.aggregate(
        [
            (*base, "12.34"),
            (*base, "26"),
            (*base, "0"),
            (*base, "15%"),
            (*base[:2], "", *base[3:], "123"),
            (*base[:4], "Medicare Advantage", "456"),
            ("73721", "inpatient", *base[2:], "789"),
        ]
    )
    assert list(prices.values()) == [{1234, 2600}]
    assert hospital.service([("73721", "CPT"), ("123", "RC")]) == "73721"
    assert hospital.service([("73721", "CDM")]) is None
    assert hospital.service([("73721", "CPT"), ("99213", "CPT")]) is None
    meta = {
        "type_2_npi": "123",
        "hospital_address": "Newport VT 05855",
        "last_updated_on": "1/1/2026",
    }
    registry = {"123": ("VT", "50019", "05855")}
    assert hospital.validate(meta, "123", "50019", registry) == "2026-01-01"
    with pytest.raises(ValueError):
        hospital.validate(meta, "123", "50001", registry)


def test_rate_catalog_can_be_refreshed_after_surgery_centers(market):
    import national_rates

    assert national_rates.catalog_matches(market.CODES)
    assert national_rates.catalog_matches(market.DISPLAY_CODES)
    assert not national_rates.catalog_matches(market.CODES | {"bad": None})


def test_nc_rejects_shifted_provider_files_and_group_plans(market):
    import national_bcbsnc_rates as nc

    rows = []
    for product, (family, _, _) in nc.NETWORKS.items():
        plan = {
            "plan_id": product + "0001",
            "issuer_name": nc.ISSUER.lower(),
            "plan_market_type": "individual",
            "plan_id_type": "hios",
        }
        rows.append(
            {
                "reporting_plans": [
                    plan,
                    {**plan, "plan_market_type": "group", "plan_id": product + "0002"},
                ],
                "in_network_files": [
                    {
                        "location": nc.ROOT
                        + "in-network-rates/2026-11-16_"
                        + family
                        + "_in-network-rates.json.gz"
                    }
                ],
            }
        )
    index = {"reporting_entity_name": nc.ISSUER.lower(), "reporting_structure": rows}
    for product, _, ids in nc.schedules(index):
        assert ids == {product + "0001"}
    rows[0]["in_network_files"] = rows[1]["in_network_files"]
    with pytest.raises(ValueError, match="Unexpected network"):
        list(nc.schedules(index))


def test_florida_individual_networks_exclude_rental_files(market):
    import national_florida_rates as fl

    index = {
        "reporting_entity_name": "FloridaBlue",
        "reporting_entity_type": "Health Insurance Issuer",
        "reporting_structure": [],
    }
    for tag, (family, _) in fl.NETWORKS.items():
        p = {
            "plan_id": "30252FL007",
            "plan_name": family,
            "plan_market_type": "individual",
            "plan_id_type": "hios",
            "issuer_name": "Florida Blue",
        }
        index["reporting_structure"].append(
            {
                "reporting_plans": [
                    p,
                    {**p, "plan_market_type": "group", "plan_id": "30252FL009"},
                ],
                "in_network_files": [
                    {
                        "location": fl.BASE
                        + "inn/FloridaBlue_"
                        + tag
                        + "_in-network-rates.json.gz"
                    },
                    {"location": fl.BASE + "burgess/file.json.gz"},
                ],
            }
        )
    assert all(ids == {"30252FL007"} for ids in fl.schedules(index).values())
    index["reporting_structure"][0]["in_network_files"][0]["location"] = (
        fl.BASE + "inn/unknown.json.gz"
    )
    with pytest.raises(ValueError, match="Unexpected medical"):
        fl.schedules(index)


def test_tennessee_checks_all_parts_on_shared_product(market):
    import national_tennessee_rates as tn

    plan = {
        "plan_id": tn.PRODUCT,
        "plan_market_type": "individual",
        "issuer_name": tn.ISSUER,
        "plan_id_type": "HIOS",
    }
    parts = [
        {
            "description": "In-Network File Network E - Home",
            "location": tn.ROOT
            + f"TCR_Output_JSON/BE01/2026-11-27_890_58M0_in-network-rates_{n:04}_of_2.json.gz",
        }
        for n in (1, 2)
    ]
    index = {
        "reporting_entity_name": tn.ISSUER,
        "last_updated_on": "2026-11-27",
        "reporting_structure": [{"reporting_plans": [plan], "in_network_files": parts}],
    }
    assert tn.links(index, "E") == [p["location"] for p in parts]
    with pytest.raises(ValueError, match="Incomplete"):
        tn.links(index, "S")
    parts.pop()
    with pytest.raises(ValueError, match="Incomplete"):
        tn.links(index, "E")


def test_michigan_issuer_network_rejects_other_hmos(market):
    import national_michigan_rates as mi

    index = {
        "reporting_entity_name": "Blue Cross Blue Shield of Michigan",
        "last_updated_on": "2026-12-01",
        "reporting_structure": [],
    }
    for issuer, family, desc, filename, _, _ in mi.NETWORKS.values():
        plan = {
            "plan_id": issuer,
            "plan_name": family,
            "plan_market_type": "Individual",
            "issuer_name": mi.ISSUER,
            "plan_id_type": "HIOS",
        }
        index["reporting_structure"].append(
            {
                "reporting_plans": [plan],
                "in_network_files": [
                    {
                        "description": desc,
                        "location": mi.BASE
                        + "mrfs/202612/2026-11-06_"
                        + filename
                        + ".json.gz",
                    }
                ],
            }
        )
    assert dict(mi.schedules(index)).keys() == mi.NETWORKS.keys()
    index["reporting_structure"][1]["reporting_plans"][0]["plan_name"] = (
        "HMO - Metro Detroit - Individual"
    )
    with pytest.raises(ValueError, match="Ambiguous"):
        list(mi.schedules(index))


def test_nc_single_npi_lookup_preserves_billing_groups(market, tmp_path):
    import national_bcbsnc_rates as nc
    from national_specialties import nc_clinician

    row = [""] * 40
    row[0], row[1], row[5], row[6], row[31] = "1234567890", "1", "Smith", "Alex", "NC"
    assert nc_clinician(row) == ["1234567890", "Alex Smith"]
    row[39] = "deactivated"
    assert nc_clinician(row) is None
    row[39], row[31] = "", "VA"
    assert nc_clinician(row) is None
    duckdb.execute(
        """COPY (SELECT * FROM (VALUES
    (1,'','1','1'),(2,'','1','1'),(2,'','2','2'),(3,'Group','1','1'),(4,'','555','1'))
    p(provider_group_id,business_name,tin,npi)) TO ? (FORMAT PARQUET)""",
        [str(tmp_path / "providers.parquet")],
    )
    duckdb.execute(
        "COPY (SELECT '1' AS npi, 'Alex Smith' AS display) TO ? (FORMAT PARQUET)",
        [str(tmp_path / "nc-clinicians.parquet")],
    )
    nc.add_clinicians(tmp_path, tmp_path)
    assert duckdb.execute(
        "SELECT business_name FROM read_parquet(?) ORDER BY provider_group_id",
        [str(tmp_path / "providers.parquet")],
    ).fetchall() == [("Alex Smith · NPI 1",), ("",), ("",), ("Group",), ("",)]


def test_organization_fallback_does_not_reassign_billing_groups(market, tmp_path):
    from national_moda import linked_organizations

    duckdb.execute(
        """COPY (SELECT * FROM (VALUES
        (1, 'Group', 'n1'), (2, '', 'n2'), (3, 'Unlinked', 'n3'), (4, 'Named practice', 'n4'))
        p(provider_group_id,business_name,npi)) TO ? (FORMAT PARQUET)""",
        [str(tmp_path / "providers.parquet")],
    )
    duckdb.execute(
        """COPY (SELECT * FROM (VALUES (1),(2),(4)) r(provider_group_id))
        TO ? (FORMAT PARQUET)""",
        [str(tmp_path / "rate_providers.parquet")],
    )
    duckdb.execute(
        """COPY (SELECT * FROM (VALUES ('n1','Other name'),('n2','Registry'))
        o(npi,legal)) TO ? (FORMAT PARQUET)""",
        [str(tmp_path / "organizations.parquet")],
    )
    linked_organizations(tmp_path, tmp_path, retain_groups=True)
    assert duckdb.execute(
        "select business_name from read_parquet(?) order by provider_group_id",
        [str(tmp_path / "providers.parquet")],
    ).fetchall() == [("Group",), ("Registry",), ("Named practice",)]


def test_institutional_setting_requires_explicit_outpatient_evidence(tmp_path):
    try:
        find_ingest_binary()
    except FileNotFoundError:
        pytest.skip("Build the Rust rate reader to test setting validation")
    path = tmp_path / "facility.json"
    rows = [
        {
            "provider_references": [i],
            "negotiated_prices": [
                {
                    "negotiated_rate": 100 + i,
                    "billing_class": "institutional",
                    **({"setting": s} if s else {}),
                }
            ],
        }
        for i, s in enumerate(["inpatient", "outpatient", "both", None, "unknown"])
    ]
    path.write_text(
        json.dumps(
            {
                "in_network": [
                    {
                        "billing_code": "45380",
                        "billing_code_type": "CPT",
                        "negotiated_rates": rows,
                    }
                ]
            }
        )
    )
    # CDPHP uses a singular key but still supplies a price array.
    rows[0]["negotiated_price"] = rows[0].pop("negotiated_prices")
    data = json.loads(path.read_bytes())
    data["in_network"][0]["negotiated_rates"] = rows
    path.write_text(json.dumps(data))
    assert run_rust_ingest(path, tmp_path / "full")["rate_rows"] == 5
    folder = tmp_path / "filtered"
    stats = run_rust_ingest(path, folder, outpatient_only=True)
    assert stats["rate_rows"] == stats["rate_provider_rows"] == 2
    assert duckdb.execute(
        "select negotiated_rate from read_parquet(?) order by 1",
        [str(folder / "rates.parquet")],
    ).fetchall() == [(101,), (102,)]


def test_georgia_primary_panel_and_new_york_embedded_network(market):
    from national_anthem_rates import MARKETS, plan_match, segments
    from national_rates import CODES

    code = "GA_HXAHMED0001"
    (primary, visits), (other, rest) = segments(code, MARKETS[code][-1])
    assert "PCP  ON" in primary and "SPC HOSPITAL" in other
    assert "99213" in visits and "99214" in rest
    assert set(visits).isdisjoint(rest) and set(visits + rest) == set(CODES)
    p = {
        "id": "41046NY0010003",
        "network": "",
        "type": "HMO",
        "name": "Anthem Gatekeeper X, Silver, ST, INN, Individual Network, Dep 25",
    }
    assert plan_match(p, "NY_HYPAMED0000")
    assert not plan_match({**p, "network": "Other"}, "NY_HYPAMED0000")
    assert not plan_match({**p, "name": "Other Individual Network"}, "NY_HYPAMED0000")


def test_alliant_exchange_only(market):
    from national_alliant_rates import BASE, ISSUER, schedules

    def row(tag, pid):
        return {
            "reporting_plans": [
                {
                    "plan_id": pid,
                    "plan_market_type": "individual",
                    "plan_id_type": "hios",
                }
            ],
            "in_network_files": [
                {
                    "location": BASE
                    + "2026-11-08_alliant-health-plans_in-network-rates-individual_"
                    + tag
                    + ".json"
                }
            ],
        }

    rows = [
        row("hoa", "83761GA011000101"),
        row("care", "83761GA013000201"),
        row("hoa", "83761GA011000300"),
    ]
    index = {"reporting_entity_name": ISSUER, "reporting_structure": rows}
    assert set.union(*schedules(index).values()) == {"83761GA0110001", "83761GA0130002"}
    rows.append(row("care", "83761GA011000101"))
    with pytest.raises(ValueError, match="product"):
        schedules(index)


def test_arkansas_parts_and_exchange_product_required(market):
    from national_arkansas_rates import PRODUCTS, ROOT, files

    product = "13262AR023"
    _, prefix, entity, slug, _ = PRODUCTS[product]
    plan = {
        "plan_id": product,
        "plan_name": prefix + " IND ON-EXCH " + entity,
        "plan_market_type": "individual",
        "plan_id_type": "hios",
    }
    urls = [
        ROOT
        + "2026-11-10_"
        + slug
        + f"_true_blue_ppo_individual_metallic_in-network-rates_{i}_of_2.json.gz"
        for i in (1, 2)
    ]
    links = [{"location": s} for s in ["https://example.org/bluecard", *urls]]
    month = "2026-12-01"
    index = {
        "reporting_entity_name": entity,
        "last_updated_on": month,
        "reporting_structure": [{"reporting_plans": [plan], "in_network_files": links}],
    }
    assert files(index, month, product) == ("2026-11-10", urls)
    links.pop()
    with pytest.raises(ValueError, match="part"):
        files(index, month, product)
    plan["plan_name"] = plan["plan_name"].replace("ON-EXCH", "OFF-EXCH")
    with pytest.raises(ValueError, match="exchange"):
        files(index, month, product)


def test_alaska_medical_file_ignores_washington_and_bundles(market):
    from national_premera_rates import alaska_file

    def entry(code):
        filename = f"2026-11-01_{code}-root_ad76a1e6-c55f-449f-b780-bb77ae9db3e7_in-network-rates.json.zip"
        return {
            "fileName": filename,
            "filePath": "2027-01-02/inNetworkRates/" + filename,
            "fileSchema": "IN_NETWORK_RATES",
            "reportingEntityName": "PREMERA BLUE CROSS",
            "lastUpdatedOn": "2027-01-02",
            "reportingPlans": [
                {"planMarketType": kind, "planIdType": "hios", "planId": pid}
                for kind, pid in [
                    ("individual", "38344AK1080001"),
                    ("group", "38344AK1080002"),
                    ("individual", "38344WA1080003"),
                ]
            ],
        }

    ak = entry("valpmak")
    wa = entry("valpmwa")
    url, ids = alaska_file({"files": [wa, ak, entry("bundle")]}, "2026-12-01")
    assert url.endswith(ak["fileName"]) and ids == {"38344AK1080001"}
    with pytest.raises(ValueError, match="missing|Missing"):
        alaska_file({"files": [wa]}, "2026-12-01")


def test_upmc_separates_select_and_partner_on_same_product(market):
    from national_upmc_rates import NETWORKS, ROOT, matched_files

    month = "2026-12-01"
    rows = []
    for i, (name, (product, *_)) in enumerate(NETWORKS.items()):
        plan = {
            "issuer_name": "UPMC Health Options",
            "plan_id_type": "HIOS",
            "plan_market_type": "individual",
            "plan_id": product + f"{i:04}",
            "plan_name": "UPMC Advantage - " + name + " Network",
        }
        rows.append(
            {
                "reporting_plans": [plan],
                "in_network_files": [
                    {
                        "location": ROOT
                        + month
                        + f"/in-network-rates/{i}-in-network-rates.json"
                    }
                ],
            }
        )
    data = {"reporting_entity_name": "UPMC Health Plan", "reporting_structure": rows}
    assert len(matched_files(data, month)) == 3
    rows[1]["reporting_plans"][0]["plan_id"] = rows[2]["reporting_plans"][0]["plan_id"]
    with pytest.raises(ValueError, match="ambiguous"):
        matched_files(data, month)


def test_cdphp_office_ranges_have_local_organizations_only(market):
    from national_cdphp_rates import ROOT

    site = market.US
    data = json.loads((site / "prices/references/CDPHP.json").read_bytes())
    assert data
    for county, record in data.items():
        assert record["kind"] == "office" and "plans" not in record
        assert any(
            p["issuer"] == "CDPHP"
            for p in json.loads((site / f"data/NY27/{county}.json").read_bytes())[
                "plans"
            ]
        )
        providers = record["providers"]
        assert all(
            p["url"].startswith(ROOT) and p["name"] and p["address"] for p in providers
        )
        for label, entries in record["services"].items():
            assert label and entries
            for idx, kind, contract, low, high in entries:
                assert (
                    providers[idx]
                    and kind == "professional"
                    and contract == "CDPHP fee schedule"
                )
                assert 0 < low <= high <= 1000000


def test_inpatient_admission_filters(tmp_path):
    try:
        find_ingest_binary()
    except FileNotFoundError:
        pytest.skip("Build the Rust reader for admission filtering")
    price = {
        "setting": "inpatient",
        "negotiated_type": "negotiated",
        "billing_class": "institutional",
        "negotiated_rate": 4500,
        "additional_information": "",
    }
    rates = [
        {"provider_references": [i], "negotiated_prices": [{**price, **override}]}
        for i, override in enumerate(
            [
                {},
                {"additional_information": "RC[0100-0219]"},
                {"negotiated_type": "per diem"},
                {"negotiated_type": "percentage"},
                {"billing_code_modifier": ["26"]},
                {"service_code": ["21"]},
                {"setting": "outpatient"},
                {"billing_class": "professional"},
                {"additional_information": None},
            ]
        )
    ]
    rates.append(
        {
            "provider_references": [100],
            "negotiated_prices": [price, {**price, "negotiated_type": "per diem"}],
        }
    )
    item = {
        "negotiation_arrangement": "ffs",
        "billing_code": "0807",
        "billing_code_type": "MS-DRG",
        "negotiated_rates": rates,
    }
    path = tmp_path / "data.json"
    path.write_text(
        json.dumps(
            {
                "in_network": [
                    item,
                    {**item, "negotiation_arrangement": "capitation"},
                    {**item, "billing_code_type": "CPT", "negotiated_rates": rates[:1]},
                ]
            }
        )
    )
    assert (
        run_rust_ingest(path, tmp_path / "out", outpatient_only=True)["rate_rows"] == 0
    )
    result = run_rust_ingest(
        path, tmp_path / "both", outpatient_only=True, include_inpatient_drg=True
    )
    assert result["rate_rows"] == result["rate_provider_rows"] == 1


def test_nebraska_narrow_network_cannot_take_national_prices(market):
    from national_sparq_rates import NE, ne_file

    day = "2027-01-01"
    wide = {
        "description": "Nebraska, Blue Cross and Blue Shield",
        "location": "https://bcbsne.mrf.bcbs.com/2026-12_260_34P0_in-network-rates.json.gz?temporary",
    }
    narrow = {
        "description": "in-network file",
        "location": NE
        + day
        + "/inNetworkRates/"
        + day
        + "_BLUEPRINTHEALTH_BCBSNE.json.gz",
    }
    plan = {
        "plan_name": "BLUEPRINT HEALTH",
        "issuer_name": "BCBSNE",
        "plan_id": "29678",
        "plan_id_type": "hios",
        "plan_market_type": "individual",
    }
    entry = {"reporting_plans": [plan], "in_network_files": [wide, narrow]}
    toc = {
        "reporting_entity_name": "BCBSNE",
        "last_updated_on": day,
        "reporting_structure": [entry],
    }
    assert ne_file(toc, "BLUEPRINT HEALTH", day) == narrow["location"]
    entry["in_network_files"] = [wide]
    with pytest.raises(ValueError):
        ne_file(toc, "BLUEPRINT HEALTH", day)
    plan["plan_name"] = "NETWORK BLUE"
    assert ne_file(toc, "NETWORK BLUE", day) == wide["location"]
    plan["plan_market_type"] = "group"
    with pytest.raises(ValueError):
        ne_file(toc, "NETWORK BLUE", day)


def test_mvp_individual_link_and_date(market):
    from national_sparq_rates import mvp_files

    pid = "56184NY0140012"
    day = "2027-01-01"
    filename = f"{day}_{pid}_MVP-Health-Care,-Inc.json.gz"
    plan = {"planId": pid, "planIdType": "hios", "planMarketType": "individual"}
    row = {
        "fileName": filename,
        "filePath": day + "/inNetworkRates/" + filename,
        "fileSchema": "IN_NETWORK_RATES",
        "lastUpdatedOn": day,
        "reportingEntityName": "MVP Health Care, Inc",
        "reportingPlans": [plan],
    }
    meta = {"files": [row]}
    assert set(mvp_files(meta, "2026-12-01")) == {pid}
    with pytest.raises(ValueError):
        mvp_files(meta, "2026-11-01")
    plan["planId"] = "56184NY0140013"
    with pytest.raises(ValueError):
        mvp_files(meta, "2026-12-01")
    plan["planMarketType"] = "group"
    assert mvp_files(meta, "2026-12-01") == {}


def test_mvp_whole_reference_must_be_one_npi(market, tmp_path):
    from national_sparq_rates import mvp_providers

    for file, query in [
        (
            "providers",
            "select * from (values (1,'A','1'),(2,'A','1'),(2,'B','2'),(3,'C','3')) t(provider_group_id,business_name,npi)",
        ),
        ("mvp-clinicians", "select '1' as npi, 'Clinician' as display"),
        ("organizations", "select '3' as npi, 'Clinic' as legal"),
    ]:
        duckdb.execute(
            "copy (" + query + ") to ? (format parquet)",
            [str(tmp_path / (file + ".parquet"))],
        )
    mvp_providers(tmp_path, tmp_path)
    assert duckdb.execute(
        "select provider_group_id,business_name from read_parquet(?) order by 1",
        [str(tmp_path / "providers.parquet")],
    ).fetchall() == [(1, "Clinician · NPI 1"), (3, "Clinic")]


def test_fee_fallback_is_specific_to_county_service_and_specialty(
    market, monkeypatch, tmp_path
):
    import national_moda as moda

    data = tmp_path / "data"
    (data / "NY").mkdir(parents=True)
    (data / "NY.json").write_text(
        json.dumps({"36001": ["Albany", None, "a"], "36003": ["Allegany", None, "a"]})
    )
    (data / "NY/a.json").write_text(json.dumps({"plans": [{"id": "plan"}]}))
    for filename, query in [
        (
            "providers",
            "select * from (values ('1','Office A'),('2','Office B'),('3','Office C')) t(npi,business_name)",
        ),
        (
            "npi",
            "select * from (values ('1','36001','Albany','12201','NY'),('2','36001','Albany','12201','NY'),('3','36003','Allegany','14701','NY')) t(npi,county,city,postal,state)",
        ),
        (
            "specialties-v2",
            "select * from (values ('1','Primary care'),('2','Specialist'),('3','Primary care')) t(npi,specialty)",
        ),
    ]:
        duckdb.execute(
            "copy (" + query + ") to ? (format parquet)",
            [str(tmp_path / (filename + ".parquet"))],
        )
    monkeypatch.setattr(moda.national_contacts, "contacts", lambda *_: {})

    def prices(*args, fee_schedule, **kwargs):
        if fee_schedule:
            return [
                ("36001", "Office A", "Albany", "12201", "99213", 99),
                ("36001", "Office B", "Albany", "12201", "99214", 125),
                ("36003", "Office C", "Allegany", "14701", "99213", 78),
            ]
        return [
            ("36001", "Office A", "Albany", "12201", "99213", 70),
            ("36001", "Office A", "Albany", "12201", "99214", 85),
        ]

    monkeypatch.setattr(moda, "prices", prices)
    rows = {
        c: d
        for c, d, _ in moda.records(
            tmp_path,
            tmp_path,
            "NY",
            {"plan"},
            tmp_path,
            unique_only=True,
            fee_fallback=True,
        )
    }
    assert rows["36001"]["feeCodes"] == ["99214"]
    assert rows["36001"]["prices"]["99213"][0] == 70
    assert rows["36001"]["prices"]["99214"][0] == 125
    assert rows["36003"]["feeCodes"] == ["99213"]


def test_bsca_requires_individual_product_name_network_and_all_silver_variants(market):
    from national_bsca_rates import ENTITY, files

    day = "2026-12-01"

    def entry(variant):
        name = f"Blue Shield Silver {variant} PPO JAN26"
        filename = (
            f"{day}_1217-{name.replace(' ', '-')}_Blue-Shield-of-California.json.gz"
        )
        return {
            "fileSchema": "IN_NETWORK_RATES",
            "reportingEntityName": ENTITY,
            "lastUpdatedOn": day,
            "fileName": filename,
            "filePath": f"{day}/inNetworkRates/{filename}",
            "reportingPlans": [
                {
                    "planName": name,
                    "planId": "70285CA129",
                    "planMarketType": "individual",
                    "planIdType": "hios",
                }
            ],
        }

    rows = [entry(x) for x in (70, 73, 87, 94)]
    matches = {"06037": {"70285CA1290001": "Silver 70 PPO"}}
    assert len(files({"files": rows}, day, "PPO", matches)) == 4
    for field, value in [
        ("planId", "70285CA127"),
        ("planMarketType", "group"),
        ("planName", "Blue Shield Silver 94 Trio HMO JAN26"),
    ]:
        wrong = entry(94)
        wrong["reportingPlans"][0][field] = value
        with pytest.raises(ValueError, match="Missing California"):
            files({"files": rows[:3] + [wrong]}, day, "PPO", matches)
    with pytest.raises(ValueError, match="Missing California"):
        files({"files": rows}, day, "HMO", matches)


def test_bsca_fingerprint_compares_price_links_and_provider_identity(market, tmp_path):
    from national_bsca_rates import fingerprint

    def sample(name, first, amount=42, provider=2, npi="1234567890"):
        folder = tmp_path / name
        folder.mkdir()
        with duckdb.connect() as db:
            for table, query in {
                "providers": f"SELECT 2 AS provider_group_id, '{npi}' AS npi",
                "rates": f"SELECT {first} AS rate_group_id, {amount} AS negotiated_rate",
                "rate_providers": f"SELECT {first} AS rate_group_id, {provider} AS provider_group_id",
            }.items():
                target = folder / (table + ".parquet")
                db.execute(f"COPY ({query}) TO '{target}' (FORMAT PARQUET)")
        return fingerprint(folder)

    reference = sample("one", 1)
    assert reference == sample("renumbered", 11)
    assert reference != sample("different-price", 1, amount=45)
    assert reference != sample("different-group", 1, provider=4)
    assert reference != sample("different-provider", 1, npi="1234567891")


def test_ohio_requires_both_anthem_labels_on_one_individual_plan(market):
    from national_anthem_rates import links, matched_ids, plan_match

    code = "OH_PATHWAY"
    pid = "29276OH0970001"
    exchange = {
        "plan_market_type": "individual",
        "plan_id_type": "HIOS",
        "issuer_name": "Anthem Inc",
        "plan_id": pid,
        "plan_name": "PATHWAY X HMO - INDIV - ANTHEM",
    }
    network = {**exchange, "plan_name": "PATHWAY HMO - INDIV - ANTHEM"}
    files = [
        {"description": "In-Network Negotiated Rates Files", "location": url}
        for url in links(code)
    ]
    assert len(files) == 3

    def entry(plans):
        return {"reporting_plans": plans, "in_network_files": files}

    both = entry([exchange, network])
    assert matched_ids([both])[code] == {pid}
    assert not matched_ids([entry([exchange]), entry([network])])
    for changed in [
        {"plan_market_type": "group"},
        {"plan_id": "29276OH0970002"},
        {"plan_name": "PATHWAY X TIERED HOSPITAL - INDIV - ANTHEM"},
        {"issuer_name": "Other"},
    ]:
        assert not matched_ids([entry([exchange, {**network, **changed}])])
    files.pop()
    assert not matched_ids([both])
    plan = {
        "id": pid,
        "type": "HMO",
        "network": "Pathway X HMO, Dental Prime, and Rx Choice Tiered Network",
    }
    assert plan_match(plan, code)
    assert not plan_match({**plan, "network": "Pathway HMO"}, code)
    assert not plan_match({**plan, "network": "Pathway X Tiered Hospital"}, code)


def test_unresolved_rate_index_distinguishes_products_files_and_exact_ids(
    market, tmp_path
):
    import gzip

    from national_rate_gaps import compare, entries

    pid = "80627OH0250002"
    rows = []
    for key, segment, linked in [
        (pid, "group", True),
        (pid, "individual", False),
        (pid[:10], "individual", True),
        ("99969OH0080550", "individual", True),
    ]:
        rows.append(
            {
                "reporting_plans": [
                    {
                        "plan_id": key,
                        "plan_market_type": segment,
                        "plan_id_type": "HIOS",
                    }
                ],
                "in_network_files": [{"location": "https://example.org/file"}]
                if linked
                else [],
            }
        )
    path = tmp_path / "index"
    path.write_bytes(gzip.compress(json.dumps({"reporting_structure": rows}).encode()))
    review = compare(entries(path, False), {pid})
    assert review["individualIdsWithFiles"] == 2
    assert review["productOnly"] == [pid[:10]] and review["exact"] == []
    meta = {
        "fileSchema": "IN_NETWORK_RATES",
        "reportingEntityName": "Medical Mutual Of Ohio",
        "lastUpdatedOn": "2026-12-01",
        "reportingPlans": [
            {"planMarketType": "individual", "planIdType": "hios", "planId": pid}
        ],
    }
    path.write_text(json.dumps({"files": [meta]}))
    assert compare(entries(path, True), {pid})["exact"] == [pid]
    assert not compare(entries(path, True), {"80627OH0250005"})["exact"]


def test_excellus_indexes_exclude_unrelated_networks_and_cross_product_prices(market):
    from national_excellus_rates import BASE, ENTITY, schedules

    day = "2026-12-01"

    def entry(product, name, parts):
        return {
            "reporting_plans": [
                {
                    "issuer_name": ENTITY,
                    "plan_market_type": "individual",
                    "plan_id_type": "hios",
                    "plan_id": product,
                    "plan_name": name,
                }
            ],
            "in_network_files": [
                {
                    "description": "Excellus EPO",
                    "location": BASE
                    + day
                    + f"/inNetworkRates/G-P6CMC0000471-innetwork-{i}_EXC_IND_N.json.zip",
                }
                for i in parts
            ],
        }

    rows = [
        entry("78124NY088", "Platinum Select", [1]),
        entry("78124NY089", "Gold Select", [1, 2]),
        entry("78124NY092", "Bassett Preferred Silver", [1]),
        entry("78124NY093", "Platinum Select", [1]),
    ]
    toc = {
        "last_updated_on": day,
        "reporting_entity_name": ENTITY,
        "reporting_structure": rows,
    }
    linked = schedules(toc, day)
    assert len(linked) == 2
    assert len(linked["78124NY089", "Gold Select"]) == 2
    assert len(linked["78124NY088", "Platinum Select"]) == 1
    rows.append(entry("78124NY089", "Gold Select", [1]))
    with pytest.raises(ValueError, match="ambiguous"):
        schedules(toc, day)
    rows.pop()
    rows[0]["in_network_files"][0]["description"] = "Commercial PPO"
    with pytest.raises(ValueError, match="Unexpected"):
        schedules(toc, day)


def test_excellus_name_and_network_must_match_both_years(tmp_path, market):
    from national_excellus_rates import eligible

    for folder in ("NY", "NY27"):
        (tmp_path / "data" / folder).mkdir(parents=True)
    (tmp_path / "data/NY.json").write_text(
        json.dumps({"36055": ["Monroe", "", "previous"]})
    )
    old = {
        "id": "78124NY0880001",
        "network": "Excellus BCBS EPO",
        "name": "Platinum Standard, Platinum",
        "type": "EPO",
        "issuer": "Excellus Health Plan, Inc",
    }
    now = {
        **old,
        "name": "Excellus · Platinum Standard · Dependent age limit 30",
        "issuer": "Excellus",
        "network": "",
    }
    links = {("78124NY088", "Platinum Standard"): frozenset({"part"})}
    (tmp_path / "data/NY27/36055.json").write_text(json.dumps({"plans": [now]}))
    for overrides in [
        {},
        {"network": "Univera EPO Local"},
        {"name": "Platinum Select, Platinum"},
        {"id": "78124NY0880007"},
    ]:
        (tmp_path / "data/NY/previous.json").write_text(
            json.dumps({"plans": [{**old, **overrides}]})
        )
        assert bool(eligible(tmp_path, links)) == (not overrides)


def test_excellus_scopes_reused_ids_and_discards_unidentified_clinicians(
    tmp_path, market
):
    from national_excellus_rates import combine

    parts = [tmp_path / "one", tmp_path / "two"]
    output = tmp_path / "merged"
    output.mkdir()
    with duckdb.connect() as db:

        def save(path, sql):
            db.execute(f"COPY ({sql}) TO ? (FORMAT PARQUET)", [str(path)])

        save(
            tmp_path / "organizations.parquet",
            "SELECT '1111111111' npi,'First Office' legal",
        )
        save(
            tmp_path / "mvp-clinicians.parquet",
            "SELECT '2222222222' npi,'Second Clinician' display",
        )
        for i, folder in enumerate(parts):
            folder.mkdir()
            people = (
                "('1111111111','private'),('2222222222','private')"
                if i == 0
                else "('2222222222','2222222222')"
            )
            save(
                folder / "providers.parquet",
                f"SELECT 1 provider_group_id,* FROM (VALUES {people}) AS entry(npi,tin)",
            )
            save(
                folder / "rate_providers.parquet",
                "SELECT 1 provider_group_id,1 rate_group_id",
            )
            save(
                folder / "rates.parquet",
                f"""SELECT 1 rate_group_id,'99213' billing_code,'CPT' billing_code_type,
                 'professional' billing_class,'NEGOTIATED' negotiated_type, {50 + i} negotiated_rate,
                 '' modifiers,'11' service_codes""",
            )
        combine(parts, output, tmp_path)
        rows = db.execute(
            """SELECT business_name,negotiated_type,negotiated_rate FROM read_parquet(?) p
                        JOIN read_parquet(?) g USING(provider_group_id)
                        JOIN read_parquet(?) r USING(rate_group_id) ORDER BY 1""",
            [
                str(output / f"{table}.parquet")
                for table in ("providers", "rate_providers", "rates")
            ],
        ).fetchall()
        assert rows == [
            ("First Office", "negotiated", 50),
            ("Second Clinician · NPI 2222222222", "negotiated", 51),
        ]


def test_wellmark_archives_must_match_individual_products(market):
    from national_wellmark_rates import BASE, NETWORKS, schedules

    day = "2026-12-01"
    rows = []
    for n in NETWORKS.values():
        p = {
            "plan_market_type": "individual",
            "plan_id_type": "hios",
            "issuer_name": "WELLMARK",
            "plan_id": n.product,
        }
        link = {
            "location": BASE
            + f"{day}/inNetworkRates/{day}_WMK_I_PLAN{n.archive}_Wellmark.json.gz"
        }
        rows.append({"reporting_plans": [p], "in_network_files": [link]})
    index = {
        "reporting_entity_name": "Wellmark",
        "last_updated_on": day,
        "reporting_structure": rows,
    }
    assert schedules(index, day).keys() == NETWORKS.keys()
    rows[-1]["reporting_plans"][0]["plan_market_type"] = "group"
    with pytest.raises(ValueError, match="Missing"):
        schedules(index, day)
    rows[-1]["reporting_plans"][0].update(
        plan_market_type="individual", plan_id="25896IA037"
    )
    with pytest.raises(ValueError, match="archive"):
        schedules(index, day)


def test_wellmark_shared_hios_product_does_not_mix_iowa_networks(market):
    from national_wellmark_rates import NETWORKS, eligible

    general, unity = NETWORKS["WMKIA"], NETWORKS["WMKUPH"]
    plan = {
        "id": "25896IA0370010",
        "issuer": unity.issuer,
        "type": "HMO",
        "network": unity.catalog,
        "name": "Wellmark Silver Primary Care | UnityPoint Health",
    }
    assert eligible(plan, unity)
    assert not eligible(plan, general)
    assert not eligible(dict(plan, network=general.catalog), general)
    assert not eligible(dict(plan, name="Wellmark Standard Silver HMO"), unity)
    assert not eligible(dict(plan, type="PPO"), unity)


def test_christus_payer_id_never_selects_network(market):
    from national_christus_rates import check_header, eligible

    day = "2026-11-05"
    header = {
        "reporting_entity_name": "christus health plan",
        "reporting_entity_type": "health insurance issuer",
        "plan_id": "52106",
        "plan_id_type": "HIOS",
        "plan_name": "CHP TX HIX",
        "plan_market_type": "individual",
        "version": "v1.0.0",
        "last_updated_on": day,
    }
    check_header(header, day, "TX")
    with pytest.raises(ValueError):
        check_header(header, day, "LA")
    for change in [
        {"plan_market_type": "group"},
        {"version": "v2.0.0"},
        {"plan_name": "CHP"},
    ]:
        with pytest.raises(ValueError):
            check_header(header | change, day, "TX")
    plan = {
        "id": "66252TX0380001",
        "network": "CHRISTUS Health Plan Texas",
        "type": "HMO",
        "issuer": "CHRISTUS Health Plan",
    }
    assert eligible([plan], "TX") == {plan["id"]}
    for change in [
        {"network": "New network"},
        {"id": "52106TX0380001"},
        {"type": "PPO"},
    ]:
        with pytest.raises(ValueError):
            eligible([plan, plan | change], "TX")


def test_christus_only_state_exchange_files(market):
    from national_christus_rates import archives

    day = "2026-11-05"
    page = "".join(
        f'<A HREF="/documents/ATEX/{day}_chp_{name}_in-network-rates.json">'
        for name in ("la-hix", "tx-hix", "christus-networks")
    )
    assert archives(page, "2026-12-01") == {"TX": day, "LA": day}
    with pytest.raises(ValueError):
        archives(page, "2027-02-01")
    with pytest.raises(ValueError):
        archives(page.replace("la-hix", "la-group"), day)


def test_louisiana_blue_networks_with_same_label_keep_separate_plans(market):
    from national_lablue_rates import BASE, BLUE, schedules

    day = "2026-12-01"
    rows = []
    for tag, pid in [("P001", "97176LA0350004"), ("P019", "97176LA0340001")]:
        plan = {
            "plan_id_type": "HIOS",
            "issuer_name": BLUE,
            "plan_market_type": "Individual",
            "plan_name": "Example " + tag + " DV",
            "plan_id": pid,
        }
        link = {
            "description": "Contains INN rates for Network Set " + tag,
            "location": BASE
            + f"mrfs/202612/2026-11-03_bcbsla_{tag}_ffs_in-network.json.gz",
        }
        rows.append(
            {
                "reporting_plans": [
                    plan,
                    plan | {"plan_market_type": "Group", "plan_id": pid[:-1] + "9"},
                ],
                "in_network_files": [
                    link,
                    {"location": "https://example.org/dental.gz"},
                ],
            }
        )
    index = {
        "reporting_entity_name": "LAHSIC",
        "reporting_structure": rows,
        "last_updated_on": day,
    }
    links = schedules(index, day, "lahsic")
    assert links["P001"][1] == {"97176LA0350004"}
    assert links["P019"][1] == {"97176LA0340001"}
    rows[1]["reporting_plans"][0]["plan_id"] = "97176LA0350004"
    with pytest.raises(ValueError, match="Conflicting"):
        schedules(index, day, "lahsic")


def test_louisiana_blue_avoids_assigning_multiple_offices_to_one_npi(tmp_path, market):
    from national_moda import resolve_billing_names

    raw = tmp_path / "providers.parquet"
    org = tmp_path / "organizations.parquet"
    duckdb.execute(
        """COPY (SELECT * FROM (VALUES
       (1,'a','First'), (2,'a','Second'),(1,'b','Third'),(2,'b','Fourth'),
       (1,'c','Only Group'), (1,'d','123456789'))
       t(provider_group_id,npi,business_name)) TO ? (FORMAT PARQUET)""",
        [str(raw)],
    )
    duckdb.execute(
        "COPY (SELECT 'a' AS npi, 'Registry Office' AS legal) TO ? (FORMAT PARQUET)",
        [str(org)],
    )
    resolve_billing_names(tmp_path, tmp_path)
    assert duckdb.execute(
        "SELECT * FROM read_parquet(?) ORDER BY 1,2", [str(raw)]
    ).fetchall() == [
        (1, "a", "Registry Office"),
        (1, "c", "Only Group"),
        (2, "a", "Registry Office"),
    ]


def test_mclaren_rewards_requires_its_own_design(market):
    from national_mclaren_rates import ENTITY, NETWORK, SOURCE, schedules

    day = "2026-11-12"
    offers = [
        {
            "issuer_name": ENTITY,
            "plan_id": "74917",
            "plan_id_type": "hios",
            "plan_name": name,
            "plan_market_type": "individual",
        }
        for name in ("690001 HMO Silver Exchange Rewards", "390001 HMO Gold")
    ]
    index = {
        "last_updated_on": day,
        "reporting_entity_name": ENTITY,
        "reporting_entity_type": "Commercial Indvl",
        "reporting_structure": [
            {"reporting_plans": offers, "in_network_files": [{"location": SOURCE}]}
        ],
    }
    plans = [
        {"issuer": NETWORK, "network": NETWORK, "id": pid, "name": name, "type": "HMO"}
        for pid, name in [
            ("74917MI0020017", "MHP Silver Exchange Rewards"),
            ("74917MI0020006", "MHP Gold"),
            ("74917MI0020018", "MHP Gold Standard"),
        ]
    ]
    assert schedules(index, day, plans)[1] == {
        "Commercial Rewards": {"74917MI0020017"},
        "Commercial Contracted": {"74917MI0020006"},
    }
    offers[0]["plan_market_type"] = "group"
    with pytest.raises(ValueError, match="Missing"):
        schedules(index, day, plans)


def test_bci_local_plan_numbers_cannot_move_networks(market):
    from national_bci_rates import ISSUER, NETWORKS, PAGE, schedules

    day = "2026-12-01"
    rows = []
    for number, header in enumerate(NETWORKS):
        p = {
            "plan_id": f"61589ID236{number:04d}",
            "plan_market_type": "Individual",
            "plan_id_type": "HIOS",
            "issuer_name": ISSUER,
            "plan_name": "POS-Medical - " + header.replace("-", " "),
        }
        link = {
            "location": PAGE
            + f"mrfs/202612/2026-11-03_BCI_{header}_ffs_in-network.json.gz"
        }
        rows.append(
            {
                "reporting_plans": [p],
                "in_network_files": [link, {"location": "https://example.org/vision"}],
            }
        )
    index = {
        "last_updated_on": day,
        "reporting_entity_name": ISSUER,
        "reporting_structure": rows,
    }
    assert schedules(index, day).keys() == NETWORKS.keys()
    rows[0]["reporting_plans"][0]["plan_id"] = rows[1]["reporting_plans"][0]["plan_id"]
    with pytest.raises(ValueError, match="Conflicting"):
        schedules(index, day)


def test_sapphire_resume_retains_only_matching_ranges(tmp_path, market):
    import gzip

    import httpx
    from national_sapphire import transfer

    path = tmp_path / "test.json.gz"
    body = gzip.compress(b"individual rates")
    part = tmp_path / "test.json.gz.part"
    tag = tmp_path / "test.json.gz.etag"
    part.write_bytes(body[:8])
    tag.write_text('"prior"')
    seen = []

    def reply(request):
        start, end = map(int, request.headers["Range"][6:].split("-"))
        end = min(end, len(body) - 1)
        seen.append((start, request.headers.get("If-Range")))
        return httpx.Response(
            206,
            headers={
                "etag": '"current"',
                "content-range": f"bytes {start}-{end}/{len(body)}",
            },
            stream=httpx.ByteStream(body[start : end + 1]),
        )

    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        url = "https://example.org/test"
        assert not transfer(client, url, path, 8)
        assert not path.exists()
        assert transfer(client, url, path, 8)
        assert seen[:3] == [(8, '"prior"'), (0, None), (8, '"current"')]
        assert path.read_bytes() == body
        assert not tag.exists() and not part.exists()


def test_sapphire_corrupt_download_never_replaces_archive(tmp_path, market):
    import gzip

    import httpx
    from national_sapphire import transfer

    def reply(request):
        return httpx.Response(
            200, headers={"content-length": "4"}, stream=httpx.ByteStream(b"oops")
        )

    path = tmp_path / "price.gz"
    path.write_bytes(b"previous")
    with (
        httpx.Client(transport=httpx.MockTransport(reply)) as client,
        pytest.raises(gzip.BadGzipFile),
    ):
        transfer(client, "https://example.org/price.gz", path)
    assert path.read_bytes() == b"previous"


def test_facility_contacts_require_exact_consistent_registry_details(tmp_path, market):
    from national_specialties import ACUTE_HOSPITALS
    from national_uhc_rates import facility_contacts, facility_groups

    assert {"282NR1301X", "282NW0100X"} <= ACUTE_HOSPITALS
    assert "282NC2000X" not in ACUTE_HOSPITALS
    (tmp_path / "asc.csv").write_text("1\n2\n3\n")
    (tmp_path / "hospitals.csv").write_text("4\n5\n6\n7\n8\n9\n")
    duckdb.execute(
        """copy (select i::varchar as npi, '12345' as county, 'Town' as city,
           '01234' as postal from range(1,11) ids(i)) to ? (format parquet)""",
        [str(tmp_path / "npi.parquet")],
    )
    duckdb.execute(
        """copy (select * from (values
        ('1', 'Shared', '1 Main','3035550101'),
        ('2', 'Different address', '2 Main','3035550102'),
        ('3', 'Different phone', '3 Main','3035550103'),
        ('4', 'Shared', '1 Main','3035550101'),
        ('5', 'Different address', '5 Main','3035550102'),
        ('6', 'Different phone', '3 Main','3035550106'),
        ('7', 'Missing phone', '7 Main',NULL),
        ('8', 'Missing phone', '7 Main','3035550108'),
        ('9', 'Invalid phone', '9 Main','0000000000'),
        ('10', 'Outside registry', '10 Main','3035550110')
        ) t(npi,legal,street,phone)) to ? (format parquet)""",
        [str(tmp_path / "organizations.parquet")],
    )
    contacts = facility_contacts(tmp_path)
    assert contacts == {("12345", "Shared", "Town", "01234"): ("1 Main", "3035550101")}
    prices = {"MS-DRG-807-HOSP": [["Shared", "Town", "01234", 4000]]}
    assert facility_groups(prices, "12345", contacts)["contacts"] == {
        "0": ["1 Main", "3035550101"]
    }
    assert "contacts" not in facility_groups(prices, "12346", contacts)


def test_wellpoint_state_medical_index(market):
    from national_wellpoint_rates import ROOT, matched_ids, medical_file, plan_match

    month = "2026-12-01"
    pid = "47501TX0030001"
    plan = {
        "plan_id": pid,
        "plan_id_type": "HIOS",
        "plan_market_type": "individual",
        "issuer_name": "Wellpoint",
        "plan_name": "Wellpoint TX Essential-INDIV-Wellpoint Essential Bronze",
    }
    files = [
        {"location": medical_file("TX")},
        {"location": ROOT + month + "_wellpoint-dental_in-network-rates.json.gz"},
    ]
    index = {
        "reporting_entity_name": "Wellpoint",
        "last_updated_on": month,
        "reporting_structure": [{"reporting_plans": [plan], "in_network_files": files}],
    }
    assert matched_ids(index, month) == {"TX": {pid}, "FL": set(), "MD": set()}
    with pytest.raises(ValueError):
        matched_ids(index, "2027-01-01")
    plan["plan_market_type"] = "group"
    assert not matched_ids(index, month)["TX"]
    plan["plan_market_type"] = "individual"
    files.append({"location": medical_file("MD")})
    with pytest.raises(ValueError):
        matched_ids(index, month)
    files.pop(0)
    with pytest.raises(ValueError):
        matched_ids(index, month)
    p = {
        "id": pid,
        "type": "POS",
        "issuer": "WellPoint",
        "network": "Wellpoint Texas Essential and Pharmacy Base Network",
    }
    assert plan_match(p, "TX")
    assert not plan_match({**p, "network": "Wellpoint Texas Essential Plus"}, "TX")
    assert not plan_match({**p, "type": "PPO"}, "TX")
    assert not plan_match({**p, "issuer": "Anthem"}, "TX")


def test_anthem_ambiguous_clinician_prices_are_excluded(tmp_path, market):
    from national_kaiser import prices

    tables = {
        "local": """SELECT *, 'GA' state, '13003' county, 'Pearson' city, '31642' postal
            FROM (VALUES (1,'Clinic'),(2,'Doctor · NPI 2222222222')) AS t(npi,business_name)""",
        "providers": "SELECT 1 provider_group_id, unnest([1,2]) npi",
        "rate_providers": "SELECT 1 provider_group_id, 1 rate_group_id",
        "rates": """SELECT 1 rate_group_id,'CPT' billing_code_type,
            'professional' billing_class,'fee schedule' negotiated_type,
            '' modifiers,'11' service_codes,* FROM (VALUES
            ('99213',60),('99213',80),('99214',90),('99214',90)) AS t(billing_code,negotiated_rate)""",
    }
    for name, sql in tables.items():
        duckdb.execute(
            f"COPY ({sql}) TO ? (FORMAT PARQUET)", [str(tmp_path / (name + ".parquet"))]
        )
    rows = prices(
        tmp_path,
        tmp_path / "local.parquet",
        "GA",
        fee_schedule=True,
        unique_clinicians=True,
    )
    assert [(r[1], r[-2], r[-1]) for r in rows] == [
        ("Clinic", "99213", 70),
        ("Clinic", "99214", 90),
        ("Doctor · NPI 2222222222", "99214", 90),
    ]


def test_urgent_visits_require_the_right_center_place_and_price(tmp_path, market):
    from national_moda import urgent_prices

    (tmp_path / "urgent.csv").write_text("1111111111\n")
    tables = {
        "organizations": "SELECT unnest(['1111111111','2222222222']) npi, 'Center' legal",
        "npi": "SELECT unnest(['1111111111','2222222222']) npi, 'CA' state, '06001' county, 'Oakland' city, '94601' postal",
        "providers": "SELECT unnest(['1111111111','2222222222']) npi, 1 provider_group_id",
        "rate_providers": "SELECT 1 provider_group_id,1 rate_group_id",
        "rates": """SELECT 1 rate_group_id,'CPT' billing_code_type,'professional' billing_class,
          '' modifiers,* FROM (VALUES
          ('99203','negotiated',88,'11,20'),('99203','negotiated',99,'11'),
          ('99203','negotiated',77,'120'),('99203','fee schedule',66,'CSTM-00'),
          ('99213','negotiated',55,'20'),('99213','negotiated',44,'20'))
          AS t(billing_code,negotiated_type,negotiated_rate,service_codes)""",
    }
    for name, sql in tables.items():
        duckdb.execute(
            f"COPY ({sql}) TO ? (FORMAT PARQUET)", [str(tmp_path / (name + ".parquet"))]
        )
    assert urgent_prices(tmp_path, tmp_path, "OR", False) == []
    for fee, price in [(True, 66), (False, 88)]:
        assert urgent_prices(tmp_path, tmp_path, "CA", fee) == [
            ("06001", "Center · NPI 1111111111", "Oakland", "94601", "99203-UC", price)
        ]


def test_urgent_refresh_preserves_existing_sites_and_removes_stale_matches(market):
    from national_urgent import add_contacts, attach

    record = {"prices": {}, "related": {}}
    original = {
        "rows": [["Clinic", "Austin", "78701", 0]],
        "schedules": [{"99203": 10000}],
        "related": {"Primary care": [0]},
        "contacts": {"0": ["10 First", "5125550101"]},
    }
    groups = json.loads(json.dumps(original))
    name = "Center · NPI 1111111111"
    observations = {"99203-UC": [[name, "Austin", "78701", 125]]}
    for _ in range(2):
        attach(record, groups, observations)
        add_contacts(
            groups,
            "48453",
            {("48453", name, "Austin", "78701"): ["20 First", "5125550102"]},
        )
        assert len(groups["rows"]) == 2 and groups["related"]["Urgent care"] == [1]
        assert groups["contacts"]["1"][0] == "20 First"
        assert record["related"]["99203-UC"][0] == 125
    attach(record, groups, {})
    assert groups == original and record == {"prices": {}, "related": {}}


def test_idaho_network_requires_reviewed_connect_summary(market):
    from national_networks import idaho_matches

    data = Path(__file__).parents[1] / "site/us/data/ID27/16001.json"
    plans = json.loads(data.read_bytes())["plans"]
    gold = next(p for p in plans if p["name"] == "ICON Gold 1500 POS")
    silver = next(p for p in plans if p["name"] == "ICON Silver 6500 POS")
    assert idaho_matches([gold]) == [gold["id"]]
    for changes in [
        {"network": "PREF"},
        {"name": "ICON Gold 2400 POS"},
        {"issuer": "Other issuer"},
        {"type": "PPO"},
        {"id": "44648ID1310007"},
        {"links": silver["links"]},
        {"links": {}},
    ]:
        assert not idaho_matches([gold | changes])


def test_inline_identifier_type_preserved(tmp_path):
    try:
        find_ingest_binary()
    except FileNotFoundError:
        pytest.skip("Build the Rust rate reader to test typed billing identifiers")
    path = tmp_path / "inline.json"
    groups = [
        {"npi": [1234567890], "tin": {"type": t, "value": "1000000002"}}
        for t in ("npi", "ein")
    ]
    path.write_text(
        json.dumps(
            {
                "in_network": [
                    {
                        "billing_code": "99213",
                        "billing_code_type": "CPT",
                        "negotiated_rates": [
                            {
                                "provider_groups": groups,
                                "negotiated_prices": [
                                    {
                                        "negotiated_rate": 15.0,
                                        "negotiated_type": "fee schedule",
                                        "billing_class": "professional",
                                    }
                                ],
                            }
                        ],
                    }
                ]
            }
        )
    )
    run_rust_ingest(path, tmp_path / "out")
    with duckdb.connect() as db:
        assert db.execute(
            "select count(distinct provider_group_id),list(tin_type order by tin_type) from read_parquet(?)",
            [str(tmp_path / "out/providers.parquet")],
        ).fetchone() == (2, ["ein", "npi"])
