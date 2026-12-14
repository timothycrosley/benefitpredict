"""Validate every national catalog, including counties sharing the same listings."""

import json
import re

from scripts.national import SBE, SITE, STATES, service_areas


def test_national_catalog():
    root = SITE / "data"
    states = json.loads((root / "states.json").read_text())
    assert len(states) == 51 and states.keys() == STATES.keys()
    seen = set()
    counties = 0
    for code, (name, year) in states.items():
        assert name == STATES[code]
        assert year == (2026 if code in SBE or code == "OR" else 2027)
        if code == "WA":
            assert not (root / "WA.json").exists()
            continue
        index = json.loads((root / (code + ".json")).read_text())
        assert index
        counties += len(index)
        for fips, (county, area, key) in index.items():
            assert re.fullmatch("[0-9]{5}", fips) and county
            assert re.fullmatch("[a-f0-9]{16}", key)
            file = root / code / (key + ".json")
            obj = json.loads(file.read_text())
            assert obj["year"] == year
            plans = obj["plans"]
            assert plans and len({p["id"] for p in plans}) == len(plans)
            allowed = {area} if isinstance(area, str) else set(area.values())
            assert all(p["rates"].keys() <= allowed for p in plans)
            assert any(p["rates"] for p in plans)
            if file in seen:
                continue
            seen.add(file)
            for p in plans:
                assert p["id"][5:7] == code
                assert p["issuer"] and p["name"]
                if year == 2027:
                    assert {
                        "Outpatient facility fee",
                        "Outpatient surgery professional fee",
                        "Inpatient hospital stay",
                        "Dialysis",
                        "Chemotherapy",
                        "Delivery and inpatient maternity care",
                    } <= p["benefits"].keys()
                assert p["rating"] in (None, 1, 2, 3, 4, 5)
                assert p["rates"] or p["id"].startswith("93689CA")
                for prices in p["rates"].values():
                    assert (
                        len(prices) in ((8,) if code in {"NY", "VT"} else (51,))
                        and min(prices) > 0
                    )
                for variant in [p, *p.get("variants", {}).values()]:
                    assert (
                        variant.get("limits", {}).keys() <= variant["benefits"].keys()
                    )
                    for key in ["ded", "max"]:
                        pairs = variant["family"][key]
                        assert len(pairs) == len(variant[key])
                        assert all(
                            a is None or b is None or 0 <= a <= b for a, b in pairs
                        )
                assert len(p["examples"]) == 3
                assert all(v is None or v > 0 for v in p["examples"])
                assert all(re.fullmatch("[0-9]{5}", z) for z in p["zips"] or [])
                assert all(
                    url.lower().startswith(("http://", "https://"))
                    for url in p.get("links", {}).values()
                )
    assert counties == 3104
    assert seen == set(root.glob("??/*.json"))


def test_partial_service_areas_union_only_within_same_issuer():
    row = {
        "issuerid": "1",
        "serviceareaid": "A",
        "coverentirestate": "false",
        "county": "Los Angeles - 06037",
        "partialcounty": "true",
        "zipcode": "90001, 90002",
    }
    data = service_areas(
        [
            row,
            dict(row, zipcode="90003"),
            dict(row, issuerid="2", partialcounty="false"),
        ],
        {},
    )
    assert data["1", "A"]["06037"] == {"90001", "90002", "90003"}
    assert data["2", "A"]["06037"] is None


def test_us_network_and_pricing_integrity():
    references = json.loads((SITE / "prices/index.json").read_text())
    covered = set(references["counties"])
    assert len(covered) > 1000
    assert covered == {p.stem for p in (SITE / "prices").glob("[0-9]????.json")}
    for name in (SITE / "data").glob("??.json"):
        rx = json.loads((SITE / "rx" / name.name).read_text())
        ids = set()
        for fips, (_, _, key) in json.loads(name.read_text()).items():
            data = json.loads((SITE / "data" / name.stem / (key + ".json")).read_text())
            sites = json.loads((SITE / "places" / (fips + ".json")).read_text())
            doctors = json.loads((SITE / "places" / fips / "index.json").read_text())
            assert all(
                (SITE / "places" / fips / (g + ".json")).is_file()
                for g in doctors["groups"]
            )
            for group in sites["matches"] + doctors.get("matches", []):
                assert all(pid[5:7] == name.stem for pid in group)
            seen_levels = set()
            for group, mask, indices in sites.get("pharmacyLevels", []):
                assert len(mask) == len(sites["matches"][group])
                assert set(mask) <= set("pn?-") and mask.strip("-")
                for i in indices:
                    assert i not in seen_levels
                    seen_levels.add(i)
                    assert sites["sites"][i][0] == "Pharmacy"
                    assert sites["sites"][i][6] == group
            for site in sites["sites"]:
                if isinstance(site[6], int):
                    assert sites["matches"][site[6]]
            for plan in data["plans"]:
                ids.add(plan["id"])
                if data["year"] == 2027:
                    assert 0 < plan["ehb"] <= 1
                    if plan["metal"] == "Silver":
                        assert set(plan["variants"]) == {"04", "05", "06"}
                    assert "Find providers" in plan["links"]
            if fips in covered:
                ref = json.loads((SITE / "prices" / (fips + ".json")).read_text())
                assert set(ref["products"]) <= {p["id"][:10] for p in data["plans"]}
                for code, (mid, count, lo, hi) in ref["prices"].items():
                    assert code in references["codes"]
                    assert count > 0 and 0 < mid < 10001 and 0 < lo <= hi
        assert set(rx) <= ids
        for key in set(rx.values()):
            file = json.loads((SITE / "rx" / (key + ".json")).read_text())
            assert file["year"] == data["year"] and file["rows"]
            assert all(
                len(rule) in (2, 3)
                and re.fullmatch("[01?]{3}", rule[1])
                and all(isinstance(v, str) for v in rule)
                for rule in file["rules"]
            )
            assert all(0 <= rule < len(file["rules"]) for _, rule, _ in file["rows"])


def test_oregon_2027_separate_from_archive():
    archive = json.loads((SITE / "data/OR.json").read_bytes())
    directory = SITE / "data/OR27"
    assert len(archive) == 36 and {f.stem for f in directory.glob("*.json")} == set(
        archive
    )
    ids = set()
    for county, (_, area, _) in archive.items():
        data = json.loads((directory / (county + ".json")).read_bytes())
        assert data["year"] == 2027 and data["plans"]
        for plan in data["plans"]:
            ids.add(plan["id"])
            assert plan["id"][5:7] == "OR" and plan["benefits"]
            prices = plan["rates"][area]
            assert len(prices) == 51 and prices == sorted(prices) and min(prices) > 0
            if county == "41051" and plan["id"] == "63474OR0600009":
                assert prices[40 - 14] == 64294
    assert len(ids) == 39
    rx = SITE / "rx/2027"
    mapping = json.loads((rx / "OR.json").read_bytes())
    assert mapping and set(mapping) <= ids
    for key in set(mapping.values()):
        assert json.loads((rx / (key + ".json")).read_bytes())["year"] == 2027


def test_pa_exchange_rate_decisions():
    root = SITE / "data"
    index = json.loads((root / "PA.json").read_bytes())
    assert len(index) == 67
    unique = {}
    locations = 0
    price_by_area = {}
    for county, (_, area, _) in index.items():
        data = json.loads((root / "PA27" / (county + ".json")).read_bytes())
        assert data["year"] == 2027
        plans = {p["id"]: p for p in data["plans"]}
        assert len(plans) == len(data["plans"]) > 0
        locations += len(plans)
        if county == "42101":
            assert len(plans) == 73
            assert plans["15983PA0010002"]["rates"][area][26] == 65938
            assert plans["98517PA0010003"]["rates"][area][26] == 44569
        if county == "42003":
            assert len(plans) == 91
            assert plans["33709PA0870019"]["rates"][area][26] == 71122
            assert "98517PA0010003" not in plans
        if county == "42079":
            assert plans["22444PA0010035"]["benefits"]["Primary care"] == "$20"
        for pid, p in plans.items():
            assert re.fullmatch(r"\d{5}PA\d{7}", pid)
            assert "-decision-indv-mkt.pdf#page=" in p["links"]["County rates"]
            assert not re.search(r"off.exchange", p["name"], re.IGNORECASE)
            band = p["rates"][area]
            assert len(band) == 51 and band == sorted(band) and min(band) > 0
            assert price_by_area.setdefault((pid, area), band) == band
            assert unique.setdefault(pid, p)["benefits"] == p["benefits"]
            if p["metal"] == "Silver":
                assert p.get("unverifiedCSR") or set(p["variants"]) == {
                    "04",
                    "05",
                    "06",
                }
    assert (len(unique), locations) == (326, 3842)
    assert sum(p["ded"][0] is not None for p in unique.values()) == 326
    assert sum(bool(p["benefits"]) for p in unique.values()) == 326
    assert sum(bool(p.get("variants")) for p in unique.values()) == 55
    from scripts.national_jefferson import schedules

    jefferson = [p for p in unique.values() if "Jefferson" in p["issuer"]]
    assert len(jefferson) == 16
    pending = schedules()
    for p in jefferson:
        assert p["name"].startswith("Jefferson Health Plans + ")
        assert p["referral"] == "No"
        assert p["summaryApprovals"]["Imaging"]
        for item in [p, *p.get("variants", {}).values()]:
            summary = item.get("summary", p["links"]["Summary of benefits"])
            pending.pop(
                summary.split("jefferson-health-plans-")[-1].removesuffix("-pa.pdf")
            )
            assert all(x is not None for x in item["examples"])
            assert item["ded"] == [x[0] for x in item["family"]["ded"]]
            assert item["max"] == [item["family"]["max"][0][0]]
    assert not pending
    from scripts.national_ibx import BASE, URL

    assert set(BASE) == {
        pid for pid in unique if pid.startswith(("31609PA", "33871PA"))
    }
    for pid, page in BASE.items():
        p = unique[pid]
        assert p["links"]["Summary of benefits"] == URL + "#page=" + str(page)
        for item in [p, *p.get("variants", {}).values()]:
            assert len(item["benefits"]) >= 24
            assert item["max"][0] == item["family"]["max"][0][0]
            assert item["ded"] == [pair[0] for pair in item["family"]["ded"]]
    assert unique["15983PA0010006"]["ded"] == [6300]
    assert unique["15983PA0010006"]["variants"]["06"]["ded"] == [0]
    assert unique["98517PA0010058"]["ded"] == [4700, 450]
    assert unique["98517PA0010003"]["benefits"]["Generic drugs"] == "$35"
    assert unique["98517PA0010003"]["benefits"]["Preferred generic drugs"] == "$4"
    rx = SITE / "rx/2027"
    mapping = json.loads((rx / "PA.json").read_bytes())
    assert set(mapping) == {
        pid
        for pid in unique
        if pid.startswith(
            (
                "15983",
                "98517",
                "22444",
                "75729",
                "19702",
                "93909",
                "16481",
                "52899",
                "31609",
                "33871",
            )
        )
    }
    for key in set(mapping.values()):
        assert json.loads((rx / (key + ".json")).read_bytes())["year"] == 2027


def test_nevada_2027_exchange():
    data = SITE / "data"
    counties = json.loads((data / "NV.json").read_bytes())
    assert len(counties) == 17
    unique = {}
    total = 0
    for county, (_, area, _) in counties.items():
        doc = json.loads((data / "NV27" / (county + ".json")).read_bytes())
        assert doc["year"] == 2027
        plans = doc["plans"]
        assert len({p["id"] for p in plans}) == len(plans)
        total += len(plans)
        for p in plans:
            pid = p["id"]
            assert pid[5:7] == "NV"
            assert "Schedule of Benefits" not in p["links"] or pid.startswith("95865")
            assert len(p["rates"][area]) == 51
            assert p["rates"][area] == sorted(p["rates"][area])
            assert unique.setdefault(
                pid, {k: v for k, v in p.items() if k != "rates"}
            ) == {k: v for k, v in p.items() if k != "rates"}
            if p["metal"] == "Silver":
                assert p.get("unverifiedCSR") or set(p["variants"]) == {
                    "04",
                    "05",
                    "06",
                }
            if county == "32003" and pid == "45142NV0010002":
                assert p["rates"][area][26] == 60432
        if county == "32003":
            assert len(plans) == 90
    assert (len(unique), total) == (110, 1016)
    assert sum(bool(p["benefits"]) for p in unique.values()) == 88
    assert sum(bool(p.get("variants")) for p in unique.values()) == 23
    assert unique["95865NV0030018"]["benefits"]["Primary care"] == "50% up to $25"
    assert unique["45142NV0010002"]["benefits"]["Preferred generic drugs"] == "$3"
    rx = SITE / "rx/2027"
    mapping = json.loads((rx / "NV.json").read_bytes())
    assert set(mapping) == {
        pid
        for pid in unique
        if pid.startswith(("45142", "84445", "35107", "95865", "60156", "11765", "43314"))
    }
    for key in set(mapping.values()):
        assert json.loads((rx / (key + ".json")).read_bytes())["year"] == 2027


def test_nj_2027_premiums():
    root = SITE / "data"
    index = json.loads((root / "NJ.json").read_bytes())
    assert len(index) == 21
    plans = {}
    listings = 0
    for county, (name, area, _) in index.items():
        data = json.loads((root / "NJ27" / (county + ".json")).read_bytes())
        assert data["year"] == 2027 and area == "1"
        available = {p["id"] + "@27" for p in data["plans"] if not p.get("localId")}
        for file in (
            SITE / "places" / (county + ".json"),
            SITE / "places" / county / "index.json",
        ):
            matches = json.loads(file.read_bytes())["matches"]
            current = {pid for group in matches for pid in group if pid.endswith("@27")}
            assert current <= available
            if county == "34001":
                assert "17970NJ0010003@27" in current
        rows = data["plans"]
        assert len({p["id"] for p in rows}) == len(rows)
        listings += len(rows)
        assert len(rows) == {
            "Hunterdon County": 25,
            "Atlantic County": 40,
            "Bergen County": 37,
            "Cape May County": 34,
        }.get(name, len(rows))
        for p in rows:
            assert plans.setdefault(p["id"], p) == p
            assert len(p["rates"]["1"]) == 51
            assert not re.search(r"off.exchange", p["name"], re.IGNORECASE)
            if p["issuer"] == "AmeriHealth" and name == "Hunterdon County":
                assert p["network"] == "Regional Preferred"
            if p.get("localId"):
                continue
            assert p["id"][5:7] == "NJ"
            assert all(p["examples"]) and p["benefits"]["Primary care"]
            if p["metal"] == "Silver":
                assert set(p["variants"]) == {"04", "05", "06"}
            for term in [p, *p.get("variants", {}).values()]:
                assert term["family"]["max"] == [[term["max"][0], 2 * term["max"][0]]]
                assert term["benefits"]["Eligible preventive care"] == "No Charge"
    assert listings == 792 and len(plans) == 40
    assert sum(bool(p["benefits"]) for p in plans.values()) == 25
    assert plans["NJ27-40262"]["rates"]["1"][26] == 51455
    assert plans["NJ27-41776"]["rates"]["1"][0] == 31959
    assert plans["23818NJ0010008"]["benefits"]["Lab tests"] == "$75"
    assert plans["23818NJ0010008"]["benefits"]["X-rays"] == "$75 after deductible"
    assert plans["17970NJ0010009"]["ded"] == [0, 250]
    assert plans["17970NJ0010003"]["variants"]["06"]["ded"] == [175]
    rx = SITE / "rx/2027"
    mapping = json.loads((rx / "NJ.json").read_bytes())
    assert set(mapping) == plans.keys() - {"NJ27-66778"}
    horizon = json.loads((rx / (mapping["NJ27-99024"] + ".json")).read_bytes())
    assert len(horizon["rows"]) == 2878
    assert sum(k == mapping["NJ27-99024"] for k in mapping.values()) == 8
    for name, flag in (
        ("OZEMPIC- semaglutide soln", "1?1"),
        ("OZEMPIC- semaglutide tab", "0?1"),
        ("pantoprazole sodium ec tab", "0?1"),
    ):
        (i,) = [i for n, i, _ in horizon["rows"] if n.startswith(name)]
        assert horizon["rules"][i][1] == flag
    changes = json.loads((rx / (mapping["NJ27-129118"] + ".json")).read_bytes())
    assert changes["partial"] == "AmeriHealth · January 2027 changes only"
    assert len(changes["rows"]) == 258
    for key in set(mapping.values()):
        assert json.loads((rx / (key + ".json")).read_bytes())["year"] == 2027


def test_billing_schedules():
    codes = json.loads((SITE / "prices/index.json").read_bytes())["codes"]
    groups = SITE / "prices/groups"
    assert {f.stem for f in groups.glob("*.json")} == set(
        json.loads((SITE / "prices/index.json").read_bytes())["counties"]
    )
    for path in groups.glob("*.json"):
        record = json.loads((SITE / "prices" / path.name).read_bytes())
        prices = record["prices"]
        data = json.loads(path.read_bytes())
        check_specialties(record, data, codes)
        for name, _, postal, index in data["rows"]:
            assert name and len(postal) == 5 and 0 <= index < len(data["schedules"])
        for schedule in data["schedules"]:
            assert schedule and schedule.keys() <= prices.keys()
            assert all(
                isinstance(n, int) and 100 <= n <= 1000000 for n in schedule.values()
            )


def test_prescription_snapshot_and_formulary_references():
    prices = json.loads((SITE / "rx/products.json").read_bytes())
    assert re.fullmatch(r"\d{4}-\d\d-\d\d", prices["date"])
    assert (
        prices["products"]["251872"][0]
        == "pantoprazole 20 MG Delayed Release Oral Tablet"
    )
    assert prices["products"]["2398842"][2] == "ML"
    assert prices["products"]["106346"][2] == "GM"
    for code, (name, unit, dose) in prices["products"].items():
        assert (
            code.isdigit()
            and unit > 0
            and (
                dose in {"ML", "GM"}
                or (dose in {"tablet", "capsule"} and dose in name.lower())
            )
        )
    for file in (SITE / "rx").rglob("????????????????.json"):
        data = json.loads(file.read_bytes())
        assert all(code == "" or code.isdigit() for _, _, code in data["rows"])


def test_california_zip_prices():
    root = SITE / "data"
    index = json.loads((root / "CA.json").read_bytes())
    assert len(index) == 58
    ids, regions, prices = set(), set(), {}
    rated = set()
    locations = listings = 0
    for county in index:
        data = json.loads((root / "CA27" / f"{county}.json").read_bytes())
        assert data["year"] == 2027
        areas = data["areas"]
        locations += len(areas)
        regions.update(areas.values())
        silver = dict.fromkeys(areas, 0)
        for plan in data["plans"]:
            listings += 1
            ids.add(plan["id"])
            if plan["rating"] is not None:
                assert 1 <= plan["rating"] <= 5
                rated.add(plan["id"])
            assert len(set(plan["zips"])) == len(plan["zips"])
            assert set(plan["rates"]) == {areas[z] for z in plan["zips"]}
            for area, band in plan["rates"].items():
                assert len(band) == 51 and min(band) > 0
                assert prices.setdefault((plan["id"], area), band) == band
            if plan["metal"] == "Silver":
                assert set(plan["variants"]) == {"04", "05", "06"}
                for z in plan["zips"]:
                    silver[z] += 1
        assert min(silver.values()) >= 2
    assert len(rated) == 208
    assert (len(ids), listings, len(regions), locations, len(prices)) == (
        213,
        1228,
        19,
        2693,
        564,
    )


def test_georgia_2027_plans_and_network_years():
    counties = json.loads((SITE / "data/GA.json").read_bytes())
    assert len(counties) == 159
    plans = {}
    listings = partial = 0
    schedules = {}
    matched = [set(), set()]
    for fips, (_, area, key) in counties.items():
        current = json.loads((SITE / "data/GA27" / (fips + ".json")).read_bytes())
        assert current["year"] == 2027 and current["plans"]
        archive = json.loads((SITE / "data/GA" / (key + ".json")).read_bytes())
        allowed = {p["id"] for p in archive["plans"]}
        for p in current["plans"]:
            pid = p["id"]
            assert pid[5:7] == "GA" and p["issuer"]
            assert pid + "@27" not in allowed
            allowed.add(pid + "@27")
            plans[pid] = p
            listings += 1
            if p["zips"]:
                partial += 1
                assert all(re.fullmatch("[0-9]{5}", z) for z in p["zips"])
            prices = p["rates"][area]
            assert schedules.setdefault((pid, area), prices) == prices
            assert len(prices) == 51 and min(prices) > 0
            for design in (p, *p.get("variants", {}).values()):
                assert {
                    "Inpatient hospital stay",
                    "Emergency ambulance",
                    "Chemotherapy",
                    "Outpatient surgery professional fee",
                    "Home health care",
                } <= design["benefits"].keys()
                assert "Rehabilitative speech therapy" in design["limits"]
            assert 0 < p["ehb"] <= 1 and p["benefits"]["Primary care"]
            assert {"Find providers", "Summary of benefits", "Drug list"} <= p[
                "links"
            ].keys()
            if p["metal"] == "Silver":
                assert set(p["variants"]) == {"04", "05", "06"}
                assert all(
                    v["benefits"] and v["summary"] for v in p["variants"].values()
                )
        for i, file in enumerate(
            [SITE / "places" / (fips + ".json"), SITE / "places" / fips / "index.json"]
        ):
            data = json.loads(file.read_bytes())
            for group in data["matches"]:
                assert set(group) <= allowed
                matched[i].update(pid for pid in group if pid.endswith("@27"))
            if i:
                assert all(len(place) == 5 for place in data["places"])
    assert (len(plans), listings, partial, len(schedules) * 51) == (
        216,
        14738,
        407,
        97971,
    )
    assert sum(bool(p["rating"]) for p in plans.values()) == 186
    assert all(matched)
    rx = SITE / "rx/2027"
    mapping = json.loads((rx / "GA.json").read_bytes())
    assert mapping.keys() <= plans.keys() and len(mapping) >= 192
    for key in set(mapping.values()):
        data = json.loads((rx / (key + ".json")).read_bytes())
        assert data["year"] == 2027 and data["rows"] and data["sources"]


def test_national_office_map_and_plan_years():
    count = 0
    for path in (SITE / "data").glob("??.json"):
        for fips, (_, _, key) in json.loads(path.read_bytes()).items():
            folder = SITE / "places" / fips
            index = json.loads((folder / "index.json").read_bytes())
            ids = {
                p["id"]
                for p in json.loads(
                    (path.parent / path.stem / (key + ".json")).read_bytes()
                )["plans"]
            }
            supplement = path.parent / (path.stem + "27") / (fips + ".json")
            if supplement.exists():
                ids.update(
                    p["id"] + "@27"
                    for p in json.loads(supplement.read_bytes())["plans"]
                )
            assert all(set(group) <= ids for group in index["matches"])
            for practice, city, z, phone, street in index["places"]:
                assert len(z) == 5
                lat, lon = index["points"][z]
                assert -90 <= lat <= 90 and -180 <= lon <= 180
            total = 0
            assert {
                p.stem
                for p in folder.glob("*.json")
                if p.stem not in {"facilities", "groups"}
            } == set(index["groups"]) | {"index"}
            for name in index["groups"]:
                rows = json.loads((folder / (name + ".json")).read_bytes())
                total += len(rows)
                for row in rows:
                    assert 0 <= row[2] < len(index["specialties"]) and 0 <= row[
                        3
                    ] < len(index["places"])
                    assert 4 <= len(row) <= 6
                    if len(row) == 6:
                        assert row[5] == 1
                    if len(row) == 5 or (len(row) == 6 and row[4] is not None):
                        assert 0 <= row[4] < len(index["matches"])
            assert total == index["count"]
            count += total
    assert count >= 3_400_000


def test_kaiser_county_rates_and_specialties():
    root = SITE / "prices"
    catalog = json.loads((root / "index.json").read_bytes())
    current = set(catalog["kaiser"])
    assert len(current) == 115
    assert (
        current
        == {p.stem for p in (root / "kaiser").glob("*.json")}
        == {p.stem for p in (root / "kaiser/groups").glob("*.json")}
    )
    assert len(current - set(catalog["counties"])) == 85
    states = {}
    for path in (SITE / "data").glob("??.json"):
        for fips, (_, _, key) in json.loads(path.read_bytes()).items():
            if fips in current:
                states[fips] = (path.stem, key)
    assert {s for s, k in states.values()} == {
        "CA",
        "CO",
        "DC",
        "GA",
        "HI",
        "MD",
        "OR",
        "VA",
    }
    for fips, (state, key) in states.items():
        plans = {
            p["id"]
            for path in (
                SITE / "data" / state / (key + ".json"),
                SITE / "data" / (state + "27") / (fips + ".json"),
            )
            if path.exists()
            for p in json.loads(path.read_bytes())["plans"]
        }
        records = json.loads((root / "kaiser" / (fips + ".json")).read_bytes())
        groups = json.loads((root / "kaiser/groups" / (fips + ".json")).read_bytes())
        assert len(records) == (2 if fips == "06107" else 1)
        for r in records:
            assert r["plans"] and set(r["plans"]) <= plans
            assert r["index"].startswith(
                "https://healthy.kaiserpermanente.org/pricing/innetwork/"
            )
            assert r["source"].endswith(".zip")
            if fips == "06107":
                assert ("93261" in r["zips"]) == (r["region"] == "SC")
            data = groups[r["region"]]
            assert data["rows"] and data["schedules"]
            for name, city, z, i in data["rows"]:
                assert name and len(z) == 5 and 0 <= i < len(data["schedules"])
                if fips == "06107":
                    assert z in r["zips"]
            for schedule in data["schedules"]:
                assert schedule and schedule.keys() <= r["prices"].keys()
                assert all(
                    isinstance(v, int) and 100 <= v <= 1000000
                    for v in schedule.values()
                )
            check_specialties(r, data, catalog["codes"])


def check_specialties(record, groups, codes):
    for service, refs in groups["related"].items():
        assert service in {
            entry[2] if len(entry) > 2 else entry[0] for entry in codes.values()
        }
        assert refs == sorted(set(refs))
        assert all(0 <= i < len(groups["rows"]) for i in refs)
    for code, (median, n, q1, q3) in record["related"].items():
        assert code in record["prices"] and n <= record["prices"][code][1]
        entry = codes[code]
        locations = groups["related"][entry[2] if len(entry) > 2 else entry[0]]
        names = {
            groups["rows"][i][0]
            for i in locations
            if code in groups["schedules"][groups["rows"][i][3]]
        }
        assert len(names) == n and 0 < q1 <= q3 and 0 < median <= (250000 if record.get("inpatientVerified") and code.startswith("MS-DRG-") else 10000)


def test_family_fields():
    from scripts.national import family_limits

    row = {
        "tehbinntier1familymoop": "$5,000 per person | $10,000 per group",
        "mehbdedinntier1familyperperson": "$0.0 per person",
        "mehbdedinntier1familypergroup": "$0 per group",
        "dehbdedinntier1familyperperson": "per person not applicable",
        "dehbdedinntier1familypergroup": "$200 per group",
    }
    assert family_limits(row, "inntier1individualmoop", False) == [[5000, 10000]]
    assert family_limits(row, "dedinntier1individual", True) == [[0, 0], [None, 200]]
    assert family_limits({}, "dedinntier1individual", False) == [[None, None]]


def test_filed_service_limits_and_price_catalog():
    from scripts.national import benefit_limits

    assert benefit_limits(
        {"quantlimitonsvc": "Yes", "limitqty": "20.0", "limitunit": "Visit(s) per Year"}
    ) == {"quantity": 20, "unit": "Visit(s) per Year"}
    assert benefit_limits({"isexclfrominnmoop": "Yes"}) == {"excluded": True}
    assert benefit_limits({"quantlimitonsvc": "Yes"}) == {"unspecified": True}
    assert benefit_limits({"quantlimitonsvc": "No"}) == {}
    index = json.loads((SITE / "prices/index.json").read_text())
    assert len(index["codes"]) >= 99
    assert index["codes"]["93000"][2] == "Cardiology"
    assert index["codes"]["E0601"][0] == "Medical equipment"
    for code in ["45380", "43239"]:
        assert index["codes"][code][0] == "Outpatient surgery professional fee"
    assert index["codes"]["71046"][0] == "X-rays"
    assert index["codes"]["70450"][0] == "Imaging"
    assert index["codes"]["97161"][0] == "Rehabilitative PT and OT"
    observed = set()
    for county in index["counties"]:
        observed.update(
            json.loads((SITE / "prices" / (county + ".json")).read_text())["prices"]
        )
    for county in index["kaiser"]:
        for region in json.loads(
            (SITE / "prices/kaiser" / (county + ".json")).read_text()
        ):
            observed.update(region["prices"])
    for county in index["networks"]:
        for item in json.loads((SITE / "prices/networks" / (county + ".json")).read_bytes()):
            observed.update(item["prices"])
    assert set(index["codes"]) == observed


def test_reviewed_benefit_documents():
    from scripts.national_sbc import examples

    assert examples(
        "The total Peg would pay is** $1,120 The total Joe would pay is $350 The total Mia would pay is $100"
    ) == [1120, 350, 100]
    for state, expected in [("OR27", 12), ("CA27", 7)]:
        plans = {}
        for file in (SITE / "data" / state).glob("*.json"):
            for plan in json.loads(file.read_bytes())["plans"]:
                if not all(plan["examples"]):
                    continue
                assert "Summary of benefits" in plan["links"]
                assert all(n > 0 for n in plan["examples"])
                assert plan["type"] in ("HMO", "EPO")
                assert (
                    plans.setdefault(plan["id"], plan)["examples"] == plan["examples"]
                )
        assert len(plans) == expected
        if state == "CA27":
            silver = plans["40513CA0380003"]
            assert silver["examples"] == [6250, 1400, 1100]
            for suffix, variant in silver["variants"].items():
                assert f"40513CA0380003-{suffix}-en-2027.pdf" in variant["sbc"]
                assert all(variant["examples"])
        else:
            assert plans["71287OR0420001"]["benefits"]["X-rays"] == "$40"
            assert plans["71287OR0420012"]["benefits"]["Lab tests"] == "$60"
            assert (
                plans["71287OR0420012"]["benefits"]["X-rays"] == "$60 after deductible"
            )
            assert (
                plans["71287OR0420014"]["benefits"]["Urgent care"]
                == "35% Coinsurance after deductible"
            )
            assert plans["39424OR1660003"]["examples"] == [6560, 2420, 2500]
    oregon = {
        p["id"]: p
        for f in (SITE / "data/OR27").glob("*.json")
        for p in json.loads(f.read_bytes())["plans"]
    }
    assert sum("family" in p for p in oregon.values()) == 20
    assert sum("introVisits" in p for p in oregon.values()) == 11
    for p in oregon.values():
        if "Standard" in p["name"] and p["metal"] in ["Bronze", "Silver"]:
            assert p["limits"]["Acupuncture"]["quantity"] == 12
            assert p["family"]["max"] == [[p["max"][0], 2 * p["max"][0]]]
            assert p["introVisits"][0] == "Primary care"
            assert p["benefits"]["Eligible preventive care"] == "No Charge"
            assert (
                p["benefits"]["Outpatient facility fee"] == p["benefits"]["Lab tests"]
            )
            assert p["benefits"]["Diabetes education"] == (
                "No Charge after deductible" if p["metal"] == "Bronze" else "No Charge"
            )


def test_rhode_island_2027_chart_and_summaries():
    root = SITE / "data"
    indexes = json.loads((root / "RI.json").read_bytes())
    assert len(indexes) == 5
    files = [(root / "RI27" / f"{county}.json").read_bytes() for county in indexes]
    assert len(set(files)) == 1
    catalog = json.loads(files[0])
    assert catalog["year"] == 2027
    plans = {p["id"]: p for p in catalog["plans"]}
    assert len(plans) == 18
    assert len([p for p in plans.values() if p["metal"] == "Silver"]) == 6
    assert sum(all(p["examples"]) for p in plans.values()) == 11
    for p in plans.values():
        assert p["localId"] and len(p["rates"]["1"]) == 51
        assert "OE2027-IF" in p["links"]["HealthSource RI comparison"]
        if p["metal"] == "Silver":
            assert set(p["variants"]) == {"04", "05", "06"}
            for v in p["variants"].values():
                assert "OE2027-CSR" in v["summary"]
                assert bool(v.get("sbc")) == p["name"].startswith("Neighborhood")
        for plan in [p, *p.get("variants", {}).values()]:
            assert plan["benefits"]["Eligible preventive care"] == "No Charge"
            assert plan["family"]["max"][0][1] == 2 * plan["max"][0]
    assert plans["RI27-05"]["family"]["ded"] == [[3800, 3800]]
    assert plans["RI27-05"]["benefits"]["Specialist"] == "$40 after deductible"
    assert plans["RI27-06"]["benefits"]["Specialist"] == "$45"
    assert plans["RI27-13"]["examples"] == [9070, 1920, 1700]
    assert plans["RI27-13"]["variants"]["06"]["family"]["max"] == [[2600, 5200]]
    assert plans["RI27-14"]["variants"]["06"]["family"]["max"] == [[2500, 5000]]
    assert [
        round(plans["RI27-18"]["rates"]["1"][a - 14] / 100) for a in (21, 40, 60)
    ] == [303, 388, 823]


def test_postal_street_aliases():
    from scripts.national_address import street_keys

    def matches(first, second):
        return not set(street_keys(first)).isdisjoint(street_keys(second))

    assert matches("80 East Adams Road", "80 E. Adams Rd")
    assert matches("220 4th Avenue Southwest", "220 4TH AVE SW")
    assert matches("3 E. 47th St.", "3 E 47TH ST")
    assert not matches("80 East Adams Road", "80 West Adams Rd")
    assert not matches("80 East Adams Road", "80 Adams Rd")
    assert not matches("80 Adams Road", "80 Adams Ave")
    assert not matches("80 Adams Road STE 2", "80 Adams Rd STE 3")
    assert not matches("80 East Road", "80 E Rd")
    assert not matches("80 Street James Road", "80 St James Rd")
    assert not matches("1 23rd Avenue", "12 3rd Ave")
    assert not matches("", "")


def test_nonlocal_samples(monkeypatch):
    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    from national_uhc_rates import FACILITY
    from scripts.national_benchmarks import aggregate, build

    def row(county, amount, n=3):
        return county, {
            "related": {"99213": [amount, n]},
            "prices": {"99214": [900, 50]},
        }

    rows = [row(f"01{i:03}", n) for i, n in enumerate([20, 40, 60, 80, 100])]
    rows += [row("01000", 40), row("01000", 50, 2)]
    rows += [
        row(str(state) + "001", price)
        for state, price in zip(range(10, 14), [100, 120, 140, 160], strict=True)
    ]
    values = aggregate(rows, ["01", "02"])
    assert aggregate([(county, {**data,"feeCodes":["99213"]}) for county,data in rows],["01"]) == {"01":{}}
    for flag in ["unspecifiedPlace", "facilityOnly", "feeSchedule", "derived"]:
        assert aggregate([(county, {**data, flag: True}) for county, data in rows], ["01"]) == {"01": {}}
    assert values["01"] == {"99213": [60, 5, "counties", 40, 80]}
    assert values["02"] == {"99213": [120, 5, "states", 100, 140]}
    assert aggregate(rows[:-1], ["02"])["02"] == {}
    assert aggregate([row("01001", i) for i in range(10)], ["01"])["01"] == {}
    expected = build()
    folder = SITE / "prices/benchmarks"
    assert set(expected) == {path.stem for path in folder.glob("*.json")}
    codes = json.loads((SITE / "prices/index.json").read_bytes())["codes"]
    for state, values in expected.items():
        assert values == json.loads((folder / (state + ".json")).read_bytes())
        # Institutional facility charges must never become nonlocal prices.
        facility = FACILITY.keys()
        assert facility.isdisjoint(values)
        assert set(values) == set(codes) - facility
        for median, n, unit, low, high in values.values():
            assert (
                unit in ("counties", "states") and n >= 5 and 0 < low <= median <= high
            )


def test_vermont_2027_exchange():
    from collections import Counter

    from scripts.national_vermont import SILVER

    root = SITE / "data"
    counties = json.loads((root / "VT.json").read_bytes())
    contents = {
        (root / "VT27" / (county + ".json")).read_bytes() for county in counties
    }
    assert len(counties) == 14 and len(contents) == 1
    doc = json.loads(contents.pop())
    assert doc["year"] == 2027
    plans = doc["plans"]
    assert len(plans) == len({p["id"] for p in plans}) == 26
    assert Counter(p["metal"] for p in plans) == {
        "Bronze": 10,
        "Silver": 8,
        "Gold": 6,
        "Platinum": 2,
    }
    for i, p in enumerate(plans):
        assert p["id"] == f"VT27-{i + 1:02}" and p["localId"]
        assert p["type"] == ("EPO" if i < 13 else "HMO")
        assert "2027" in p["links"]["Summary of benefits"]
        assert all(x > 0 for x in p["examples"])
        prices = p["rates"]["1"]
        assert len(prices) == 8 and prices[1] == prices[0] * 2
        assert (
            prices[2] == prices[3] == prices[4] and prices[5] == prices[6] == prices[7]
        )
        if i - 13 in SILVER:
            assert tuple(prices[j] for j in (0, 1, 2, 5)) == SILVER[i - 13]
        if p["metal"] == "Silver":
            assert set(p["variants"]) == {"05", "06"}
            for variant in p["variants"].values():
                assert (
                    variant["examples"] == [None] * 3
                    and "PCB-Silver" in variant["summary"]
                )
    assert plans[1]["rates"]["1"][0] == 151855
    assert plans[15]["rates"]["1"][0] == 131333
    assert plans[9]["max"] == [11100] and plans[9]["rxSublimit"] == 1750
    assert plans[16]["family"]["ded"] == [[6300, 12600]]
    assert plans[6]["examples"] == [1590, 1040, 920]


def test_ny_2027_exchange_counties_and_tiers():
    root = SITE / "data"
    counties = json.loads((root / "NY.json").read_bytes())
    assert len(counties) == 62
    plans = {}
    listings = 0
    for fips, (name, area, key) in counties.items():
        archive = json.loads((root / "NY" / (key + ".json")).read_bytes())
        current = json.loads((root / "NY27" / (fips + ".json")).read_bytes())
        assert current["year"] == 2027 and archive["year"] == 2026
        rows = current["plans"]
        ids = {p["id"] for p in rows}
        assert len(ids) == len(rows) > 0
        assert ids <= {p["id"] for p in archive["plans"]}
        assert any(p["nyStandard"] and p["metal"] != "Catastrophic" for p in rows)
        if name in {
            "Clinton County",
            "Essex County",
            "Hamilton County",
            "St. Lawrence County",
            "Franklin County",
        }:
            assert not any(p["issuer"] == "MVP Health Care" for p in rows)
        for p in rows:
            listings += 1
            plans[p["id"]] = p
            assert p["id"][5:7] == "NY" and not p["id"].startswith("74289")
            assert list(p["rates"]) == [area]
            values = p["rates"][area]
            assert len(values) == 8 and all(
                isinstance(v, int) and v > 0 for v in values
            )
            assert "ApprRatesTemplate" in p["links"]["Approved rates (download)"]
            if p["nyStandard"]:
                assert "Standard benefit chart" in p["links"]
                assert p["family"]["max"][0][1] == 2 * p["max"][0]
    assert (listings, len(plans), len({p["issuer"] for p in plans.values()})) == (
        4473,
        236,
        11,
    )
    assert sum(bool(p["benefits"]) for p in plans.values()) == 236
    assert plans["11177NY0010001"]["rates"]["4"] == [
        80176,
        160352,
        136300,
        136300,
        136300,
        228502,
        228502,
        228502,
    ]


def test_idaho_county_rates_and_silver_documents():
    root = SITE / "data"
    counties = json.loads((root / "ID.json").read_bytes())
    assert len(counties) == 44
    plans = {}
    listings = 0
    for fips, (_, area, archive) in counties.items():
        data = json.loads((root / "ID27" / (fips + ".json")).read_bytes())
        assert data["year"] == 2027
        assert (
            json.loads((root / "ID" / (archive + ".json")).read_bytes())["year"] == 2026
        )
        assert len({p["id"] for p in data["plans"]}) == len(data["plans"])
        for p in data["plans"]:
            listings += 1
            plans[p["id"]] = p
            assert "off exchange" not in p["name"].lower()
            assert list(p["rates"]) == [area]
            band = p["rates"][area]
            assert len(band) == 51 and band == sorted(band) and band[0] > 0
            assert (
                f"PM.County={(int(fips[-3:]) + 1) // 2}&" in p["links"]["County rates"]
            )
            if p["metal"] == "Silver" and not p.get("unverifiedCSR"):
                assert set(p["variants"]) == {"04", "05", "06"}
                for variant in p["variants"].values():
                    assert variant["summary"].startswith("https://")
                    assert variant["max"][0] <= p["max"][0]
                    assert "Primary care" in variant["benefits"]
    assert (listings, len(plans)) == (1974, 143)
    assert sum(bool(p["benefits"]) for p in plans.values()) == 128
    assert sum("variants" in p for p in plans.values()) == 52
    assert sum(not p["localId"] for p in plans.values()) == 116


def test_dc_2027_rate_columns_and_benefit_versions():
    root = SITE / "data"
    data = json.loads((root / "DC27/11001.json").read_bytes())
    assert data["year"] == 2027
    plans = data["plans"]
    assert len(plans) == len({p["id"] for p in plans}) == 24
    care = {p["name"]: p for p in plans if p.get("localId")}
    assert len(care) == 13
    # Carrier rate booklet pp. 18–19. Use names to catch reversed HSA pairs.
    for title, hmo, ppo in [
        ("HSA Bronze 6500 Virtual Connect Plus", 55464, 61311),
        ("Essential Bronze 7500", 58311, 62486),
        ("Essential Silver 4850", 67777, 72732),
        ("HSA Gold 1750 Virtual Connect Plus", 75787, 83302),
        ("Essential Gold 500", 81765, 88993),
        ("Essential Platinum 0", 93498, 100851),
    ]:
        for network, cents in [("BlueChoice HMO", hmo), ("BluePreferred PPO", ppo)]:
            band = care[network + " " + title]["rates"]["1"]
            assert len(band) == 51 and band[26] == cents and band == sorted(band)
            assert len(set(band[:7])) == 1
    assert (
        care["BlueChoice HMO Young Adult 12000 Virtual Connect Plus"]["rates"]["1"][26]
        == 28946
    )
    kp = [p for p in plans if not p.get("localId")]
    assert sum(len(p.get("variants", {})) for p in kp) == 9
    assert {p["id"][-2:] for p in kp if "proposedRates" not in p} == {"05", "07", "08"}
    age40 = {
        "01": 92012,
        "02": 83360,
        "17": 90030,
        "11": 87262,
        "13": 72335,
        "04": 69783,
        "16": 62742,
        "10": 58896,
    }
    for p in kp:
        if "proposedRates" in p:
            band = p["proposedRates"]
            assert len(band) == 51 and band == sorted(band)
            assert band[26] == age40[p["id"][-2:]]
            assert p["links"]["Proposed premiums"].endswith(
                "#page=13" if p["id"].endswith("10") else "#page=12"
            )
            for age, (low, high) in p["rateExamples"].items():
                assert low <= (band[int(age) - 14] + 50) // 100 <= high
        assert not p["rates"] and p["rateExamples"]["27"]
        assert p["id"] + "-01" in p["links"]["Summary of benefits"]
        assert all(v is not None for v in p["examples"])
        if p["metal"] == "Silver":
            assert set(p["variants"]) == {"04", "05", "06"}
            for key, v in p["variants"].items():
                assert p["id"] + "-" + key in v["summary"]
                assert all(x is not None for x in v["examples"])


def test_maryland_2027_marketplace_rates_and_service_areas():
    root = SITE / "data"
    counties = json.loads((root / "MD.json").read_bytes())
    assert len(counties) == 24
    ids, partial, listings = {}, set(), 0
    for code, (_, area, _) in counties.items():
        data = json.loads((root / "MD27" / f"{code}.json").read_bytes())
        plans = data["plans"]
        assert data["year"] == 2027
        assert len(plans) == len({p["id"] for p in plans}) in (33, 43)
        listings += len(plans)
        for p in plans:
            pid = p["id"]
            ids[pid] = p
            prices = p["rates"][area]
            assert len(prices) == 51 and prices == sorted(prices)
            if pid == "28137MD0370024":
                assert prices[26] == 54528
            if pid == "90296MD0610016":
                assert prices[26] == 48981
            if p["type"] == "PPO":
                assert pid.startswith("94084") == (code in {"24031", "24033"})
            if p.get("zips"):
                partial.add(code)
                assert p["id"].startswith("90296") and len(p["zips"]) <= 30
            if p["metal"] == "Silver":
                assert p.get("unverifiedCSR") or set(p["variants"]) == {
                    "04",
                    "05",
                    "06",
                }
    assert partial == {"24009", "24017", "24021"}
    assert listings == 902 and len(ids) == 47
    assert "90296MD0610010" not in ids
    assert all(p["benefits"] for p in ids.values())
    assert ids["72375MD0070032"]["variants"]["05"]["ded"] == [1125, 150]
    assert ids["72375MD0070029"]["ded"] == [0, 6000]


def test_uhc_2027_formularies_and_summaries():
    from scripts.national_uhc_rx import DOCUMENTS, product_name
    from scripts.national_uhc_sbc import HASHES, fee

    assert product_name("baclofen oral tablet 10 mg, 20 mg, 5 mg") is None
    assert product_name("ACARBOSE TAB 25MG · acarbose tab 50 mg") is None
    assert product_name("gabapentin oral capsule") is None
    assert fee("$15 copay /visit, deductible does not apply", 1000) == "$15"
    assert fee("0% coinsurance", 1000) == "No Charge after deductible"
    seen = set()
    for state, (_, _, count, url, _, expected) in DOCUMENTS.items():
        root = SITE / "rx/2027"
        mapping = json.loads((root / (state + ".json")).read_bytes())
        plans = {
            p["id"]: p
            for f in (SITE / "data" / (state + "27")).glob("*.json")
            for p in json.loads(f.read_bytes())["plans"]
            if p["issuer"] == "UnitedHealthcare"
        }
        assert len(plans) == count
        (key,) = {mapping[pid] for pid in plans}
        data = json.loads((root / (key + ".json")).read_bytes())
        assert data["sources"] == [url] and len(data["rows"]) == expected
        if state == "NY":
            assert any(
                code == "251872" and data["rules"][i][:2] == ["Tier 1", "001"]
                for _, i, code in data["rows"]
            )
        if state == "NJ":
            continue
        for pid, p in plans.items():
            assert p["links"]["Drug list"] == url
            for suffix, v in {"01": p, **p.get("variants", {})}.items():
                key = pid + "-" + suffix
                seen.add(key)
                link = v.get("summary") or p["links"]["Summary of benefits"]
                assert key in link and all(v["examples"])
                assert "Tier 3 drugs" in v["benefits"]
    assert seen == set(HASHES)


def test_exchange_network_and_drug_years():
    rx = SITE / "rx"
    pid = "69461AL0110004"
    key = json.loads((rx / "AL.json").read_bytes())[pid]
    data = json.loads((rx / f"{key}.json").read_bytes())
    assert data["year"] == 2027
    assert any("JSON_Drugs_UHCALEX_HIX.json" in u for u in data["sources"])
    assert any(
        c == "251872" and data["rules"][r] == ["PREFERRED-GENERIC", "000"]
        for _, r, c in data["rows"]
    )
    for path in ("01073.json", "01073/index.json"):
        directory = json.loads((SITE / "places" / path).read_bytes())
        assert any(pid in group for group in directory["matches"])
    for folder, year in ((rx, 2026), (rx / "2027", 2027)):
        mapping = json.loads((folder / "OR.json").read_bytes())
        kaiser = {v for k, v in mapping.items() if k.startswith("71287OR")}
        assert kaiser
        for key in kaiser:
            drug = json.loads((folder / f"{key}.json").read_bytes())
            assert drug["year"] == year and drug["rows"]
            assert any("/kporg/data/or/drugs.json" in url for url in drug["sources"])


def test_rate_units_and_settings(monkeypatch):
    import duckdb

    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    from national_rates import rate_filter

    for kaiser in (False, True):
        rows = duckdb.sql(f"""
          WITH sample AS (SELECT *, string_split(service_codes, ',') places
            FROM (VALUES
              ('E0601','HCPCS','12','RR'),
              ('E0601','HCPCS','12','NU'),
              ('A7038','HCPCS','12','NU'),
              ('A7038','HCPCS','12','RR'),
              ('45380','CPT','24',''),
              ('45380','CPT','21',''),
              ('43239','CPT','22',''),
              ('43239','CPT','11,22',''),
              ('43239','CPT','22','51'),
              ('93306','CPT','11','26'),
              ('93306','CPT','11',''),
              ('80053','CPT','81',''),
              ('99214','CPT','211',''),
              ('99214','CPT','11,12','')
            ) AS x(billing_code,billing_code_type,service_codes,modifiers))
          SELECT billing_code,service_codes,modifiers FROM sample WHERE {rate_filter(kaiser=kaiser)}
        """).fetchall()
        expected = [
            ("E0601", "12", "RR"),
            ("A7038", "12", "NU"),
            ("45380", "24", ""),
            ("43239", "22", ""),
            ("93306", "11", ""),
            ("80053", "81", ""),
        ]
        if kaiser:
            expected.append(("99214", "11,12", ""))
        assert sorted(rows) == sorted(expected)

    special = duckdb.sql(f"""
        WITH sample AS (SELECT *,string_split(service_codes,',') places FROM
          (VALUES ('99214','CPT','11','AF'),('99204','CPT','11,12','AF'),
          ('99213','CPT','11','AF'),('99214','CPT','11','53'),
          ('99204','CPT','02','95,AF'),('99214','CPT','11',''),
          ('90834','CPT','11','AF')) AS x(billing_code,billing_code_type,service_codes,modifiers))
        SELECT billing_code FROM sample WHERE {rate_filter(kaiser=True, specialist_af=True)}
    """).fetchall()
    assert sorted(special) == [("99204",), ("99214",)]


def test_medical_preapproval_wording():
    from scripts.national_approvals import note

    text = "Pre-certification is not required for the first 5 visits."
    row = {
        "benefitname": "Nutritional Counseling",
        "explanation": text,
        "iscovered": "Covered",
    }
    assert note(row) == ["Nutrition counseling", "Nutritional Counseling", text]
    assert note(dict(row, explanation="Check with your provider.")) is None
    assert note(dict(row, iscovered="Not Covered")) is None
    assert note(dict(row, benefitname="Generic Drugs")) is None
    assert note(
        dict(row, explanation="", exclusions="Prior authorization may be required.")
    )[2].startswith("Exclusions")


def test_plan_exclusions_and_explanations():
    from scripts.national_approvals import benefit_note

    row = {"benefitname": "Well Baby Visits and Care", "iscovered": "Yes"}
    assert benefit_note(row) is None
    assert benefit_note(
        dict(row, explanation="See   policy", exclusions="Extra tests")
    ) == [
        "Well-baby care",
        "Well Baby Visits and Care",
        "Yes",
        "See policy",
        "Extra tests",
    ]
    check_filing_matches("filings")


def test_medical_preapproval_filing_matches():
    check_filing_matches("approvals")


def check_filing_matches(dataset):
    from scripts.national_approvals import AUTH, sources

    folder = SITE / dataset
    markets = json.loads(
        (folder / "markets.mjs")
        .read_text()
        .removeprefix("export default ")
        .strip()
        .rstrip(";")
    )
    assert sorted(p.stem for p in folder.glob("*.json")) == markets
    states = json.loads((SITE / "data/states.json").read_text())
    urls = dict(sources())
    for key in markets:
        state, year = key[:2], int(key[2:])
        assert states[state][1] == year
        data = json.loads((folder / (key + ".json")).read_text())
        assert data["source"] in urls.values()
        valid = set()
        for path in (SITE / "data" / state).glob("*.json"):
            for plan in json.loads(path.read_bytes())["plans"]:
                valid.update(
                    plan["id"] + "-" + suffix
                    for suffix in ["01", *plan.get("variants", {})]
                )
        assert data["plans"].keys() <= valid
        for indexes in data["plans"].values():
            assert indexes and sorted(set(indexes)) == indexes
            for i in indexes:
                if dataset == "approvals":
                    label, name, text = data["notes"][i]
                    assert label and name and AUTH.search(text)
                else:
                    label, name, _, explanation, exclusions = data["notes"][i]
                    assert label and name and (explanation or exclusions)


def test_virtual_visit_evidence_and_exceptions():
    from scripts.national_video import offers

    folder = SITE / "video"
    markets = json.loads(
        (folder / "markets.mjs")
        .read_text()
        .removeprefix("export default ")
        .strip()
        .rstrip(";")
    )
    assert sorted(p.stem for p in folder.glob("*.json")) == markets
    for market in markets:
        source = json.loads((SITE / "filings" / (market + ".json")).read_bytes())
        terms = json.loads((folder / (market + ".json")).read_bytes())
        assert source["source"] == terms["source"]
        assert terms["plans"] == {
            pid: eligible
            for pid, ids in source["plans"].items()
            if (eligible := offers(source, ids))
        }
    sample = [
        "Urgent care",
        "Urgent Care Centers or Facilities",
        "Covered",
        "Virtual urgent care services provided by Oscar-designated virtual care providers are covered in full.",
        "",
    ]
    assert offers({"notes": [sample]}, [0])
    for changed in [
        sample[:3] + [sample[3] + " After deductible.", ""],
        sample[:4] + ["Only one visit"],
        ["Specialist", *sample[1:]],
    ]:
        assert not offers({"notes": [changed]}, [0])
        if changed[0] == sample[0]:
            assert not offers({"notes": [sample, changed]}, [0, 1])


def test_travel_filings():
    from scripts.national_travel import access

    root = SITE / "travel"
    markets = json.loads(
        (root / "markets.mjs").read_text().split("default ")[1].strip(";\n")
    )
    assert sorted(p.stem for p in root.glob("*.json")) == markets
    assert len(markets) == 50
    for key in markets:
        data = json.loads((root / (key + ".json")).read_bytes())
        assert data["source"].startswith(
            ("https://download.cms.gov/", "https://www.cms.gov/")
        )
        for pid, index in data["plans"].items():
            assert pid[5:7] == key[:2] and pid[-2:] in {"01", "04", "05", "06"}
            text, label = data["terms"][index]
            assert text
            if "emergency only" in text.lower() or "only in emergent" in text.lower():
                assert not label
    r = {
        "issuerid": "37160",
        "plantype": "PPO",
        "nationalnetwork": "Yes",
        "outofserviceareacoverage": "Yes",
    }
    assert not access(r, "Emergency and urgent services only")
    assert not access(r, "BlueCard PPO")


def test_california_individual_formularies():
    from scripts.national_ca_rx import product_name

    root = SITE / "rx/2027"
    mapping = json.loads((root / "CA.json").read_bytes())
    ids = {
        p["id"]
        for path in (SITE / "data/CA27").glob("*.json")
        for p in json.loads(path.read_bytes())["plans"]
        if p["issuer"]
        in {
            "Blue Shield PPO",
            "Blue Shield HMO",
            "Kaiser",
            "Health Net PPO",
            "Health Net HMO",
            "Anthem HMO",
            "Anthem EPO",
            "Sharp",
        }
    }
    assert ids == mapping.keys() and len(ids) == 166
    for prefix, count, flags in [("40513", 3322, "??0"), ("70285", 3353, "001")]:
        (key,) = {k for pid, k in mapping.items() if pid.startswith(prefix)}
        data = json.loads((root / (key + ".json")).read_bytes())
        assert data["year"] == 2027 and len(data["rows"]) == count
        for name, i, code in data["rows"]:
            tier, restrictions, note = data["rules"][i]
            if "QLC" in note:
                assert restrictions.endswith("1")
            assert re.fullmatch("[01?]{3}", restrictions) and name
            if "Medical benefit" in tier:
                assert not code
        assert [
            data["rules"][i][:2] for _, i, code in data["rows"] if code == "251872"
        ] == [["Tier 1", flags]]
    assert product_name("ibuprofen tab 800 mg") == "ibuprofen 800 MG Oral Tablet"
    assert product_name("ibuprofen susp 100 mg/5ml") is None
    assert (
        product_name("pantoprazole sodium for delayed release susp packet 40 mg")
        is None
    )


def test_health_net_dual_column_drug_list():
    from scripts.national_ca_rx import strengths

    root = SITE / "rx/2027"
    mapping = json.loads((root / "CA.json").read_bytes())
    keys = [v for k, v in mapping.items() if k.startswith("67138CA")]
    assert len(keys) == 61 and len(set(keys)) == 1
    data = json.loads((root / (keys[0] + ".json")).read_bytes())
    assert data["year"] == 2027 and len(data["rows"]) == 3208
    assert all(re.fullmatch("[01?]{3}", flags) for _, flags, _ in data["rules"])
    items = {n: (data["rules"][ref], code) for n, ref, code in data["rows"]}
    assert "Sodium-Glucose Co-Transporter Inhibitors" not in items
    assert items["ibuprofen tabs 800 mg"] == (["Tier 1", "000", ""], "197807")
    assert items["pantoprazole sodium TBEC"] == (
        ["Tier 1", "001", "Strength unspecified · QL(1 EA daily)"],
        "",
    )
    assert items["armodafinil 50 MG"][0][1] == "100"
    assert items["modafinil"][0][1] == "011"
    assert items["aspirin CHEW"][0][0].startswith("Check preventive")
    assert strengths("ibuprofen TABS 400 MG, 600 MG") == [
        "ibuprofen tabs 400 mg",
        "ibuprofen tabs 600 mg",
    ]
    assert strengths("ibuprofen TABS 400, 600 MG") == ["ibuprofen TABS 400, 600 MG"]


def test_retail_tier_documents():
    from scripts.national_tiers import documents, verified

    records = json.loads(
        (SITE / "rx/tiers.mjs").read_text().removeprefix("export default ").strip(";\n")
    )
    plans = documents(SITE)
    assert len(records) == 162 and set(records) == set(plans)
    assert sum(map(len, records.values())) == 339
    for pid, urls in plans.items():
        assert records[pid] == [
            urls[k].split("/")[-1].removesuffix(".pdf") for k in sorted(urls)
        ]
    text = "01/01/2027 - 12/31/2027 Generic drugs (Tier 1) Preferred brand drugs (Tier 2) Non-preferred brand drugs\n(Tier 3) Specialty drugs (Tier 4)"
    assert verified(text)
    assert not verified(text.replace("2027", "2026"))
    assert not verified(text.replace("Preferred brand", "Non-preferred brand"))
    assert not verified(text.replace("Tier 4", "Tier 5"))


def test_numbered_retail_schedules():
    from scripts.national_tiers import BLUE, documents

    for state, issuer in BLUE.items():
        schedules = json.loads(
            (SITE / "rx/retail" / (state + "2027.json")).read_bytes()
        )
        mapping = json.loads((SITE / "rx" / (state + ".json")).read_bytes())
        urls = documents(SITE, {issuer})
        assert len(schedules) == (37 if state == "AL" else 32)
        assert set(schedules) == {
            pid + "-" + suffix for pid, variants in urls.items() for suffix in variants
        }
        for pid, variants in urls.items():
            data = json.loads((SITE / "rx" / (mapping[pid] + ".json")).read_bytes())
            tiers = {t for t, _ in data["rules"]}
            for suffix, url in variants.items():
                key = pid + "-" + suffix
                record = schedules[key]
                assert record["url"] == url
                assert len(record["charges"]) == len(tiers)
                assert record["tier4Approval"] == (state == "WY")
                for index, charge in enumerate(record["charges"]):
                    if charge is None:
                        assert pid == "11269WY0170018" and suffix != "01" and index == 3
                    else:
                        assert re.fullmatch(
                            r"(No Charge|\$\d+|\d+%)( after deductible)?", charge
                        )


def test_family_income_levels():
    from scripts.national_eligibility import levels

    data = json.loads(
        (SITE / "eligibility-data.mjs")
        .read_text()
        .split("export default ")[1]
        .strip()
        .rstrip(";")
    )
    assert data.keys() == STATES.keys()
    assert all(
        len(row) == 8
        and all(100 <= n <= 400 for n in row[:5])
        and 0 < row[5] <= 133
        and row[6] in (0, 95, 133)
        for row in data.values()
    )
    assert (
        levels("CA", "208 208–261 142 142–261 133 108–261 –5 317 208")
        == data["CA"][:5]
        == [261, 261, 261, 261, 208]
    )
    assert (
        levels("FL", "206 192–206 140 – 133 112–133 2106 – 191")
        == data["FL"][:5]
        == [206, 210, 210, 210, 191]
    )
    assert (
        levels("MN", "275 275–2837 275 – 275 – – 278 278")
        == data["MN"][:5]
        == [283, 283, 275, 275, 278]
    )
    assert (
        levels("VA", "143 – 143 – 143 109–143 200 200 143; 200")
        == data["VA"][:5]
        == [200] * 5
    )
    assert data["ME"][5:] == [100, 133, 300]
    assert data["FL"][5:] == [22, 0, 22]
    assert data["UT"][5:] == [33, 133, 0]
    assert data["GA"][5:] == [25, 95, 0]


def test_minnesota_county_benchmarks():
    import pytest

    from scripts.national_minnesota import SOURCE, parse

    data = json.loads((SITE / "standards/MN2027.json").read_bytes())
    index = json.loads((SITE / "data/MN.json").read_bytes())
    rows = data["counties"]
    assert data["source"] == SOURCE
    assert len(rows) == 87 and rows.keys() == index.keys()
    for row in rows.values():
        assert 2 <= len(row["issuers"]) == len(set(row["issuers"])) <= 4
        assert 40000 < row["adult"] < row["family"] < 130000
    line = "Saint Louis       Aspirus, Blue Plus, HPIC, MIC  4 $ 535.80 $ 935.83"
    one = {"27137": index["27137"]}
    assert parse(line, one) == {"27137": rows["27137"]}
    assert rows["27053"]["adult"] == 48292
    assert rows["27173"]["family"] == 99684
    for bad in [line.replace(" 4 ", " 3 "), line + "\n" + line, ""]:
        with pytest.raises(ValueError):
            parse(bad, one)


def test_blue_cross_pharmacy_provider_and_drug_matches():
    for county, pid in [
        ("17031", "36096IL0810080"),
        ("35001", "75605NM0390072"),
        ("20091", "94248KS0560004"),
        ("29095", "34762MO0590004"),
    ]:
        data = json.loads((SITE / "places" / f"{county}.json").read_bytes())
        assert any(
            row[0] == "Pharmacy"
            and isinstance(row[6], int)
            and pid in data["matches"][row[6]]
            for row in data["sites"]
        )
        if county == "17031":
            doctors = json.loads((SITE / "places/17031/index.json").read_bytes())
            assert any(pid in group for group in doctors["matches"])
        state = pid[5:7]
        if state in {"IL", "NM"}:
            mapping = json.loads((SITE / "rx" / f"{state}.json").read_bytes())
            data = json.loads((SITE / "rx" / (mapping[pid] + ".json")).read_bytes())
            assert data["year"] == 2026
            assert any(
                code == "251872" and data["rules"][rule] == ["PREFERRED-GENERIC", "001"]
                for _, rule, code in data["rows"]
            )


def test_hcsc_standard_summaries():
    from scripts.national_hcsc import SCHEDULES, SOURCES, benefits

    assert len(SOURCES) == len(SCHEDULES) == 39
    seen = set()
    for state in ("IL", "NM"):
        data = json.loads((SITE / "standards" / f"{state}2026.json").read_bytes())
        assert data["year"] == 2026
        assert set(data["plans"].values()) == data["designs"].keys()
        for key, design in data["designs"].items():
            filename = design["url"].split("/")[-1]
            assert filename in SOURCES and filename[4:13] == key
            assert filename.endswith(f"-{state.lower()}-2026.pdf")
            assert design["benefits"] == benefits(key)
            seen.add(filename)
    assert seen == SOURCES.keys()
    assert benefits("bhsa82bav")["Preferred brand drugs"] == "$50 after deductible"
    assert benefits("ghsh30cnn")["Preferred generic drugs"] == "$10"
    assert "Emergency room" not in benefits("ghsh30cnn")


def test_sanford_schedules_and_group_weights(monkeypatch):
    import pytest

    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    from national_sanford import ROOT, aggregate, individual_files

    url = ROOT + "2026-10-20_SHP-SANFORD-HEALTH-PLAN-4_in-network-rates.json.zip"
    entry = {
        "reporting_plans": [{"plan_market_type": "individual"}],
        "in_network_files": [{"location": url}],
    }
    index = {
        "reporting_entity_name": "Sanford Health Plan",
        "reporting_structure": [
            entry,
            entry,
            dict(
                entry,
                reporting_plans=[{"plan_market_type": "group"}],
                in_network_files=[{"location": "group"}],
            ),
            dict(entry, in_network_files=None),
        ],
    }
    assert individual_files(index) == [url]
    entry["in_network_files"][0]["location"] = "https://example.org/" + url
    with pytest.raises(ValueError):
        individual_files(index)
    rows = aggregate(
        [
            [("38017", "a", "99213", 100), ("38017", "b", "99213", 200)],
            [("38017", "a", "99213", 120)],
        ]
    )
    assert rows["38017"]["99213"][:2] == [155, 2]


def test_sanford_county_benchmarks_only():
    root = SITE / "prices"
    catalog = json.loads((root / "index.json").read_bytes())
    assert (
        sorted(p.stem for p in (root / "sanford").glob("*.json")) == catalog["sanford"]
    )
    assert {county[:2] for county in catalog["sanford"]} == {"38", "46"}
    for county in catalog["sanford"]:
        data = json.loads((root / "sanford" / f"{county}.json").read_bytes())
        assert data.keys() == {"date", "sources", "index", "prices"}
        assert data["prices"] and data["prices"].keys() <= catalog["codes"].keys()
        for amount, count, q1, q3 in data["prices"].values():
            assert amount > 0 and count >= 1 and 0 < q1 <= q3


def test_moda_standard_schedules(monkeypatch):
    import pytest

    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    from national_moda import BASE, schedules

    date = "2026-12-01"
    source = f"{BASE}InNetwork/{date}_moda_0280_in-network-rates.json.gz"

    def entry(pid, name, location):
        return {
            "reporting_plans": [
                {
                    "plan_market_type": "individual",
                    "plan_id_type": "hios",
                    "plan_id": pid,
                    "plan_name": name,
                }
            ],
            "in_network_files": [
                {"location": location},
                {"location": "https://example.org/rental"},
            ],
        }

    pid = "73836AK0940001"
    index = {
        "reporting_entity_name": "Moda Health Plan, Inc",
        "last_updated_on": date,
        "reporting_structure": [
            entry(pid, "Standard", source),
            entry(pid, "Standard OOA", "unused"),
            entry(pid, "Standard - AI/AN Limited", "unused"),
            entry("80588ID0010008", "Standard", "unused"),
        ],
    }
    assert schedules(index, {"AK"}) == {"AK": (source, {pid})}
    index["reporting_structure"].append(
        entry(pid, "Standard", source.replace("0280", "0281"))
    )
    with pytest.raises(ValueError):
        schedules(index, {"AK"})


def test_moda_group_rates():
    root = SITE / "prices"
    catalog = json.loads((root / "index.json").read_bytes())
    counties = catalog["moda"]
    for folder in [root / "moda", root / "moda/groups"]:
        assert counties == sorted(p.stem for p in folder.glob("*.json"))
    states = {"02": "AK", "16": "ID", "41": "OR"}
    assert set(states) == {county[:2] for county in counties}
    for county in counties:
        state = states[county[:2]]
        key = json.loads((SITE / "data" / f"{state}.json").read_bytes())[county][2]
        plans = json.loads((SITE / "data" / state / f"{key}.json").read_bytes())[
            "plans"
        ]
        data = json.loads((root / "moda" / f"{county}.json").read_bytes())
        assert data["plans"] and set(data["plans"]) <= {p["id"] for p in plans}
        assert data["network"] == ("Affinity" if state == "OR" else "ModaSelect")
        assert data["source"].startswith(
            "https://mrf.modahealth.com/mrf/Moda/InNetwork/"
        )
        assert data["prices"] and data["prices"].keys() <= catalog["codes"].keys()
        groups = json.loads((root / "moda/groups" / f"{county}.json").read_bytes())
        assert groups["rows"] and groups["schedules"]
        for indices in groups["related"].values():
            assert 0 <= min(indices) <= max(indices) < len(groups["rows"])


def test_kaiser_regional_drug_lists():
    from scripts.national_kaiser_rx import DOCUMENTS, MARKETS, document_key

    for prefix, (region, years) in MARKETS.items():
        for year, expected in years.items():
            folder = SITE / "rx"
            if year == 2027:
                folder = folder / "2027"
            mapping = json.loads((folder / f"{prefix[5:]}.json").read_bytes())
            selected = [key for pid, key in mapping.items() if pid.startswith(prefix)]
            assert len(selected) == expected and len(set(selected)) == 1
            data = json.loads((folder / f"{selected[0]}.json").read_bytes())
            document = DOCUMENTS[document_key(region, year)]
            assert data["year"] == year and data["sources"] == [document[0]]
            assert len(data["rows"]) == document[3]
            assert all(code == "" for _, _, code in data["rows"])
            items = {name: data["rules"][ref] for name, ref, _ in data["rows"]}
            if region == "mas":
                assert items["XIFAXAN"][1] == "101"
                tier, flags, note = items["pantoprazole sodium"]
                assert "Tier 1" in tier and "Medical service drug" in tier
                assert note.startswith("Strength unspecified")
                assert all(
                    rule[2].startswith("Strength unspecified") for rule in data["rules"]
                )
            elif region == "ga":
                assert items["SEGLENTIS"][1] == "011"
                assert items["pantoprazole sodium"][0] == "Tier 4 (non-preferred)"
                assert items["tadalafil (pulmonary hypertension)"][1] == "?00"
                assert all(
                    rule[2].startswith("Strength unspecified") for rule in data["rules"]
                )
            else:
                tier, flags, note = items[
                    "pantoprazole oral tablet,delayed release (dr/ec) 20 mg, 40 mg"
                ]
                assert (
                    tier
                    == (
                        "Generic (preferred generic)"
                        if year == 2027
                        else "Tier 2 (preferred generic)"
                    )
                    and flags == "000"
                )
                assert note == "Maintenance medication"
                assert any(rule[1][1] == "1" for rule in data["rules"])


def test_formulary_refresh_protects_missing_published_sources(tmp_path):
    import pytest

    from scripts.national_rx import check_sources

    (tmp_path / "MD.json").write_text('{"some-plan":"mylist"}')
    (tmp_path / "mylist.json").write_text('{"sources":["https://example.org/list"]}')
    check_sources(tmp_path, {"https://example.org/unused"})
    with pytest.raises(ValueError, match="Cannot replace published formulary"):
        check_sources(tmp_path, {"https://example.org/list"})


def test_sanford_and_cambia_directory_matches():
    for county, pid in [
        ("38017", "89364ND0090007"),
        ("46099", "31195SD0080007"),
        ("41051", "77969OR5280022@27"),
        ("49035", "22013UT2630017"),
        ("16001", "44648ID1310007"),
    ]:
        doctors = json.loads((SITE / "places" / county / "index.json").read_bytes())
        assert any(pid in group for group in doctors["matches"])
        if county == "16001":
            assert all(
                not i.endswith("@27")
                for group in doctors["matches"]
                for i in group
                if i.startswith("44648ID")
            )
        if county[:2] in {"38", "46"}:
            data = json.loads((SITE / "places" / f"{county}.json").read_bytes())
            assert any(
                row[0] == "Pharmacy"
                and isinstance(row[6], int)
                and pid in data["matches"][row[6]]
                for row in data["sites"]
            )


def test_colorado_marketplace_directory():
    root = SITE / "data"
    counties = json.loads((root / "CO.json").read_bytes())
    plans = {}
    assert len(counties) == 64
    for county in counties:
        obj = json.loads((root / "CO27" / (county + ".json")).read_bytes())
        assert obj["year"] == 2027 and len(obj["reference40"]) == 3
        assert obj["plans"] and any(p["coloradoOption"] for p in obj["plans"])
        for plan in obj["plans"]:
            assert plan["id"][5:7] == "CO" and plan["quoteRequired"]
            assert not plan["rates"]
            if plan["id"].startswith("21032CO"):
                assert len(plan["benefits"]) >= 19
                assert plan["links"]["Summary of benefits"].endswith(
                    plan["id"] + "-01-en-2027.pdf"
                )
            elif (
                plan["id"].startswith(("76680CO", "97879CO", "11555CO"))
                and "Summary of benefits" in plan["links"]
            ):
                assert len(plan["benefits"]) >= 19
                assert (
                    plan["benefits"]["Tier 2 drugs"]
                    == plan["benefits"]["Generic drugs"]
                )
                assert plan["id"] in plan["links"]["Summary of benefits"]
            elif plan["id"].startswith("55584CO"):
                assert "Tier 5 drugs" in plan["benefits"]
            elif plan["id"] in {"76680CO0220030", "76680CO0220062"}:
                code = "031Y" if plan["id"].endswith("0030") else "035B"
                assert plan["links"]["Plan contract"] == (
                    f"https://eoc.anthem.com/eocdps/{code}IND01012027"
                )
                assert len(plan["benefits"]) == 18
                assert plan["benefits"]["Eligible preventive care"] == "No Charge"
                assert plan["benefits"]["Medical equipment"] == "No Charge after deductible"
                assert plan["limits"]["Rehabilitative PT and OT"]["quantity"] == 20
                assert plan["initialCopays"] == {"Primary care": [3, 30]}
            else:
                assert len(plan["benefits"]) == 5
            assert len(plan["links"]) == (5 if plan["id"].startswith("55584CO") else 4)
            assert all(url.startswith("https://") for url in plan["links"].values())
            assert plans.setdefault(plan["id"], plan) == plan
    reviewed = [
        p
        for p in plans.values()
        if p["id"].startswith(("21032CO", "11555CO", "76680CO", "97879CO"))
        and "Summary of benefits" in p["links"]
    ]
    assert len(reviewed) == 116
    for plan in reviewed:
        assert all(x is not None and x >= 0 for x in plan["examples"])
        assert {
            "Lab tests",
            "Imaging",
            "Outpatient mental health",
            "Outpatient facility fee",
            "Outpatient surgery professional fee",
            "Medical equipment",
            "Eligible preventive care",
        } <= plan["benefits"].keys()
        assert ("X-rays" not in plan["benefits"]) == bool(plan.get("designatedNetwork"))
    assert sum("Inpatient hospital stay" in p["benefits"] for p in reviewed) == 112
    assert sum(bool(p.get("virtualCare")) for p in reviewed) == 50
    assert len(plans) == 148
    assert len({p["issuer"] for p in plans.values()}) == 6


def test_colorado_exact_strengths():
    from scripts.national_kaiser_rx import matched_strengths

    rx = SITE / "rx"
    products = json.loads((rx / "products.json").read_bytes())["products"]
    mapping = json.loads((rx / "2027/CO.json").read_bytes())
    data = json.loads(
        (rx / "2027" / (mapping["21032CO0410073"] + ".json")).read_bytes()
    )
    matches = matched_strengths(data["rows"], data["rules"], products)
    assert json.loads(json.dumps(matches)) == data["strengths"]
    assert len({code for doses in matches.values() for _, code in doses if code}) > 500
    names = [
        "pantoprazole oral tablet,delayed release (dr/ec) 20 mg, 40 mg",
        "pantoprazole oral tablet 20 mg",
        "pantoprazole oral capsule 20 mg",
        "pantoprazole oral tablet,delayed release (dr/ec) 20 mcg",
        "pantoprazole oral tablet extended release 24 hr 20 mg",
    ]
    rows = [(name, 0, "") for name in names]
    rules = [["Generic (preferred generic)"]]
    result = matched_strengths(rows, rules, products)
    assert list(result) == [0]
    assert [code for _, code in result[0]] == ["251872", "314200"]
    assert not matched_strengths(rows, [["Brand (preferred brand)"]], products)
    duplicated = {**products, "other": products["251872"]}
    assert matched_strengths(rows, rules, duplicated)[0][0][1] == ""


def test_ambetter_summaries():
    from scripts.national_ambetter import SOURCES, benefits

    seen = set()
    for state in ("IL", "KY"):
        schedules = json.loads((SITE / "standards" / f"{state}2026.json").read_bytes())
        assert schedules["year"] == 2026
        for pid, schedule in schedules["ambetter"].items():
            assert pid[5:7] == state
            assert schedule["url"] == f"https://api.centene.com/SBC/2026/{pid}-01.pdf"
            assert schedule["benefits"] == benefits(pid)
            assert len(schedule["benefits"]) == 21
            seen.add(pid)
    assert seen == SOURCES.keys()
    assert len(seen) == 27


def test_louisiana_retail_schedules():
    from collections import Counter

    from scripts.national_louisiana import validate_lists
    from scripts.national_tiers import documents

    records = json.loads((SITE / "rx/retail/LA2027.json").read_bytes())
    plans = documents(SITE, {"19636LA", "97176LA"})
    assert len(plans) == 48
    assert {
        pid + "-" + suffix: url
        for pid, variants in plans.items()
        for suffix, url in variants.items()
    } == {key: r["url"] for key, r in records.items()}
    assert Counter(len(r["charges"]) for r in records.values()) == {2: 44, 3: 5, 4: 56}
    assert all(r["laBlue"] for r in records.values())
    assert (
        records["97176LA0340010-06"]["charges"][1] == "20% up to $250 after deductible"
    )
    validate_lists(SITE, records)


def test_local_facility_networks():
    check_local_networks("facilities", "37119")


def test_local_practice_groups():
    check_local_networks("groups", "48201")


def check_local_networks(directory, example):
    places = SITE / "places"
    manifest = (places / f"{directory}.mjs").read_text()
    counties = json.loads(manifest.split("Set(")[1].split(")")[0])
    assert sorted(p.parent.name for p in places.glob(f"*/{directory}.json")) == counties
    covered = set()
    for state in (SITE / "data").glob("??.json"):
        current = state.parent / (state.stem + "27")
        for county, (_, _, key) in json.loads(state.read_bytes()).items():
            if county not in counties:
                continue
            covered.add(county)
            path = (
                current / (county + ".json")
                if current.is_dir()
                else state.parent / state.stem / (key + ".json")
            )
            plans = json.loads(path.read_bytes())
            ids = {
                p["id"] + ("@27" if current.is_dir() else "") for p in plans["plans"]
            }
            data = json.loads((places / county / f"{directory}.json").read_bytes())
            assert data["year"] == plans["year"]
            assert data["sites"] and data["matches"]
            assert all(group and set(group) <= ids for group in data["matches"])
            unique = set()
            unmapped = data.get("unmapped", [])
            assert all(0 <= i < len(data["sites"]) for i in unmapped)
            for i, (kind, name, street, city, z, phone, group) in enumerate(
                data["sites"]
            ):
                if street.upper().startswith(
                    ("SERVING ", "SERVICING ", "VIRTUAL VISIT ONLY")
                ):
                    assert i in unmapped

                assert (
                    kind != "Pharmacy"
                    and name
                    and street
                    and len(data["points"][z]) == 2
                )
                assert not phone or re.fullmatch(r"[0-9]{10}", phone)
                assert 0 <= group < len(data["matches"])
                if directory == "groups":
                    assert kind == "Practice group"
                unique.add((kind, name, street, city, z))
            assert len(unique) == len(data["sites"])
    assert sorted(covered) == counties and example in covered


def test_facility_categories_and_mapping(monkeypatch):
    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    import national_facilities as fac

    for street in [
        "Servicing Harris County",
        "1 TELEHEALTH",
        "PO Box 23",
        "Virtual Visit Only Provider",
    ]:
        assert not fac.mappable(street)
    assert fac.mappable("One Perkins Square")
    assert fac.mappable("200 Main Rd Suite 101 Telehealth Available")
    directory = json.loads((SITE / "places/17031/facilities.json").read_bytes())
    assert directory["year"] == 2026
    listing = next(
        s for s in directory["sites"] if s[1] == "900 N MICHIGAN SURGICAL CTR LLC"
    )
    assert listing[0] == "Surgery center" and listing[2].endswith("FLR 15")
    assert "36096IL0810080" in directory["matches"][listing[6]]
    for term, category in [
        ("FREE STANDING DIALYSIS", "Dialysis"),
        ("LAB - INDEPENDENT", "Lab"),
        ("URGENT CARE CLINIC", "Urgent care"),
        ("SLEEP STUDY CENTER", "Sleep study center"),
    ]:
        assert fac.CATEGORIES[term] == category


def test_mixed_facility_and_retail_files(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    import national_facilities as fac
    import national_pharmacies as ph

    pid = "73836AK0930001"
    county = "02020"
    postal = {("AK", "99501"): county}
    catalogs = {county: (2027, {pid}, "")}
    address = {
        "state": "AK",
        "city": "Anchorage",
        "zip": "99501",
        "address": "101 Main St",
        "phone": "9075550100",
    }
    row = {
        "type": "FACILITY",
        "npi": "1234567890",
        "facility_name": "Example",
        "facility_type": ["HOSPITAL"],
        "addresses": [address],
        "plans": [{"plan_id": pid, "years": [2027]}],
    }
    assert next(fac.listings(row, postal, catalogs))[3] == {pid}
    practice = dict(
        row,
        type="GROUP",
        group_name="Example practice",
        addresses=[dict(address, address1="Ste B")],
    )
    (entry,) = fac.listings(practice, postal, catalogs, groups=True)
    assert entry == (
        county,
        (
            "Practice group",
            "Example practice",
            "101 Main St Ste B",
            "Anchorage",
            "99501",
        ),
        "9075550100",
        {pid},
    )
    for change in [
        {"type": "FACILITY"},
        {"npi": ""},
        {"plans": [{"plan_id": pid, "years": [2026]}]},
        {"addresses": [dict(address, state="OR")]},
        {"group_name": ""},
        {
            "addresses": [
                dict(
                    address, address="TELEMEDICINE PROVIDER", address1="CALL 5551234567"
                )
            ]
        },
        {"addresses": [dict(address, address="PO Box 12")]},
        {
            "addresses": [
                dict(address, address="101 Main St", address1="Telehealth only")
            ]
        },
        {"facility_type": ["PHARMACY"]},
    ]:
        assert not list(
            fac.listings(dict(practice, **change), postal, catalogs, groups=True)
        )

    for change in [
        {"type": "GROUP"},
        {"facility_type": ["HOSPITAL", "PHARMACY"]},
        {"facility_type": ["HOSPITAL", "ITS PHARMACY"]},
        {"facility_type": ["Hospital", "Non Member Acute Care"]},
        {
            "facility_type": [
                "Renal Dialysis Facility",
                "Renal Dialysis - Non Contracting",
            ]
        },
        {"facility_type": ["HOSPITAL", "RETAIL PHARMACY"]},
        {"plans": [{"plan_id": pid, "years": [2026]}]},
        {"plans": [{"plan_id": "99999AK0930001", "years": [2027]}]},
        {"addresses": [dict(address, state="OR")]},
    ]:
        assert not list(fac.listings(dict(row, **change), postal, catalogs))

    monkeypatch.setattr(ph, "US", tmp_path)
    monkeypatch.setattr(ph, "SOURCES", [])
    url = next(u for u in ph.MODA if "AK.json" in u)
    monkeypatch.setattr(ph, "MIXED", {url})
    data = tmp_path / "data/AK"
    data.mkdir(parents=True)
    (data / "plans.json").write_text(json.dumps({"year": 2027, "plans": [{"id": pid}]}))
    (tmp_path / "pharmacies.csv").write_text(
        "AK,99501,Example,101 Main St,Anchorage,9075550100,1234567890\n"
    )
    file = ph.filename(tmp_path / "providers", url)
    file.parent.mkdir()
    row["facility_type"] = ["FACILITY"]
    for street, expected in [
        ("101 Main St", {"1234567890": [pid]}),
        ("102 Main St", {}),
    ]:
        address["address"] = street
        file.write_text(json.dumps([row]))
        ph.build(tmp_path)
        assert json.loads((tmp_path / "listed.json").read_bytes()) == expected
        assert not fac.extract([file], postal, catalogs, {"1234567890"})


def test_colorado_2027_plan_drug_lists():
    from scripts.national_colorado_rx import DOCUMENTS

    folder = SITE / "rx/2027"
    mapping = json.loads((folder / "CO.json").read_bytes())
    for prefix, (count, link, url, _, size) in DOCUMENTS.items():
        selected = {
            p["id"]
            for f in (SITE / "data/CO27").glob("*.json")
            for p in json.loads(f.read_bytes())["plans"]
            if p["links"]["Drug list"] == link
        }
        assert len(selected) == count
        assert selected == {pid for pid in mapping if pid.startswith(prefix)}
        (key,) = {mapping[pid] for pid in selected}
        data = json.loads((folder / (key + ".json")).read_bytes())
        assert data["year"] == 2027 and data["sources"] == [url]
        assert len(data["rows"]) == size
        prices = json.loads((SITE / "rx/products.json").read_bytes())["products"]
        matched = [(name, code) for name, _, code in data["rows"] if code]
        matched.extend(
            (name, code)
            for doses in data.get("strengths", {}).values()
            for name, code in doses
            if code
        )
        assert matched and all(code in prices for _, code in matched)
        assert all("pantoprazole tablet 20mg" != name for name, _ in matched)
        if prefix == "76680CO":
            assert any(
                name == "gabapentin oral capsule 300 mg"
                and prices[code][0].lower() == "gabapentin 300 mg oral capsule"
                for name, code in matched
            )
        rows = {name: data["rules"][rule] for name, rule, _ in data["rows"]}
        if prefix == "76680CO":
            assert rows["OZEMPIC (1 MG/DOSE) SUBCUTANEOUS SOLUTION PEN-INJECTOR"][
                :2
            ] == ["Tier 3", "101"]
            assert rows["JARDIANCE ORAL TABLET"][:2] == ["Tier 3", "011"]
        elif prefix == "97879CO":
            assert rows["pantoprazole tablet 20mg"] == ["Tier 2", "000", ""]
            assert rows["OZEMPIC INJECTION 4MG/3ML"] == [
                "Tier 3",
                "101",
                "Benefit maximum quantity 3 ml per 28 days.",
            ]
            assert "risperidone tablet 0.25 orally disintegrating tablet" in rows
        else:
            assert rows["JARDIANCE TAB"][0] == "Not covered"
            assert rows["pantoprazole EC tab (PROTONIX equiv)"] == [
                "Tier 2",
                "000",
                "Strength unspecified",
            ]
            assert (
                next(r for n, r in rows.items() if n.startswith("DEXCOM G6 SENSOR"))[1]
                == "?11"
            )


def test_select_health_2027_schedules():
    from scripts.national_select import DOCUMENTS

    seen = set()
    for state, n in [("ID", 37), ("NV", 10), ("CO", 22)]:
        plans = {
            p["id"]: p
            for f in (SITE / "data" / (state + "27")).glob("*.json")
            for p in json.loads(f.read_bytes())["plans"]
            if p["issuer"] in ("SelectHealth", "Select Health")
        }
        assert len(plans) == n
        for pid, p in plans.items():
            assert pid[5:7] == state and not p.get("localId")
            if p["metal"] == "Silver":
                assert set(p["variants"]) == {"04", "05", "06"}
            for suffix, v in {"01": p, **p.get("variants", {})}.items():
                key = pid + "-" + suffix
                product = DOCUMENTS[key][0]
                seen.add(key)
                assert product in (
                    v.get("payment") or p["links"]["Member payment summary"]
                )
                assert product in (
                    v.get("summary") or p["links"]["Summary of benefits"]
                )
                assert all(i is not None for i in v["examples"])
                assert len(v["ded"]) == len(v["family"]["ded"])
                assert v["family"]["max"][0][0] == v["max"][0]
                assert "Tier 5 drugs" in v["benefits"]
                assert ("Tier 6 drugs" in v["benefits"]) == (
                    "t6_" in p["links"]["Drug list"]
                )
                if "Primary care" in v["virtualCare"]:
                    assert v["benefits"]["Virtual care"] == "No Charge"
    assert seen == set(DOCUMENTS) and len(seen) == 153


def test_separate_2027_reference_prices():
    from scripts.national_premiums import STATES as reference_states

    total = split = 0
    for code in reference_states:
        data = json.loads((SITE / "premiums" / (code + "2027.json")).read_text())
        areas = data["counties"]
        assert (
            areas.keys()
            == json.loads((SITE / "data" / (code + ".json")).read_text()).keys()
        )
        assert len(data["curve"]) == 51
        assert data["curve"][26] == {"MA": 1393, "DC": 975}.get(code, 1278)
        total += len(areas)
        for row in areas.values():
            for rates in row["rates"]:
                if code == "IL":
                    assert row["baseAge"] == 21
                    assert len(row["issuers"]) == len(rates) in (3, 4)
                    if len(rates) == 4:
                        assert rates[3] <= rates[1]
                else:
                    assert len(rates) == (3 if code == "ME" else 2)
                assert all(isinstance(amount, int) and amount > 0 for amount in rates)
            if len(row["rates"]) > 1:
                split += 1
                assert code == "MA"
                assert all(re.fullmatch(r"0\d{4}", z) for z in row["zips"])
                assert set(row["zips"].values()) == set(range(len(row["rates"])))
        if code == "MN":
            for fips in ("27169", "27157", "27055", "27045"):
                assert areas[fips]["rates"][0][1] == 65329 * 12
    assert (total, split) == (614, 9)


def test_geisinger_marketplace_drug_rules():
    from scripts.national_geisinger import FORMULARY, SOURCE, products

    root = SITE / "rx/2027"
    mapping = json.loads((root / "PA.json").read_text())
    keys = {mapping[pid] for pid in mapping if pid.startswith(("22444PA", "75729PA"))}
    (key,) = keys
    data = json.loads((root / (key + ".json")).read_text())
    assert data["sources"] == [SOURCE, FORMULARY]
    assert len(data["rows"]) == 5189
    drugs = {name: (data["rules"][i], code) for name, i, code in data["rows"]}
    assert drugs["pantoprazole sodium 20 mg tab dr"] == (
        ["Tier 3", "000", ""],
        "251872",
    )
    assert drugs["pantoprazole sodium 40 mg packet"] == (["Tier 3", "100", ""], "")
    assert drugs["ONGENTYS (25 MG CAP, 50 MG CAP)"][0][1] == "011"
    rule, code = drugs["AMJEVITA 10 MG/0.2ML SOLN PRSYR"]
    assert (
        not code
        and rule[1] == "?01"
        and "new starts" in rule[2]
        and "28 DAYS" in rule[2]
    )
    assert drugs["AREXVY"][0][1] == "?01"
    assert "16 units per 28 days" in drugs["sumatriptan succinate 100 mg tab"][0][2]
    ids = {"example 10 mg oral tablet": "1234"}
    assert list(products("example (10 mg tab, 20 mg tab dr)", ids)) == [
        ("example 10 mg tab", "1234"),
        ("example 20 mg tab dr", ""),
    ]
    for name in (
        "example 10 mg tab dr",
        "example 10 mg cap",
        "example hcl 10 mg tab",
        "EXAMPLE 10 MG TAB",
    ):
        assert list(products(name, ids)) == [(name, "")]


def test_group_price_geography():
    from scripts.national_price_maps import geography

    root = SITE / "prices"
    index = json.loads((root / "index.json").read_bytes())
    counties = (
        set(index["counties"])
        | set(index["kaiser"])
        | set(index["moda"])
        | set(index["networks"])
    )
    assert {p.stem for p in (root / "maps").glob("*.json")} == counties
    for county in counties:
        data = json.loads((root / "maps" / f"{county}.json").read_bytes())
        assert data == geography(SITE, county)
        for postal, (lat, lon) in data["points"].items():
            assert re.fullmatch(r"\d{5}", postal)
            assert -90 <= lat <= 90 and -180 <= lon <= 180


def test_county_zip_centers():
    counties = {
        county
        for path in (SITE / "data").glob("??.json")
        for county in json.loads(path.read_bytes())
    }
    root = SITE / "places" / "centers"
    assert {p.stem for p in root.glob("*.json")} == counties
    unique = {}
    for county in counties:
        points = json.loads((root / f"{county}.json").read_bytes())
        assert points
        for postal, xy in points.items():
            assert re.fullmatch(r"\d{5}", postal)
            assert -90 <= xy[0] <= 90 and -180 <= xy[1] <= 180
            assert unique.setdefault(postal, xy) == xy
    assert "01001" in unique
    assert len(unique) > 30000


def test_county_zip_overlap(tmp_path):
    from scripts.national_distance import load_centers

    (tmp_path / "reference").mkdir()
    (tmp_path / "reference/zcta.txt").write_text(
        "GEOID|INTPTLAT|INTPTLONG\n01001|42.01|-72.63\n"
    )
    (tmp_path / "tab20_zcta520_county20_natl.txt").write_text(
        "GEOID_COUNTY_20|GEOID_ZCTA5_20|AREALAND_PART\n"
        "01001|01001|4\n01003|01001|222\n01005|01001|0\n"
    )
    assert load_centers(tmp_path, {"01001", "01003", "01005"}) == {
        "01001": {"01001": [42.01, -72.63]},
        "01003": {"01001": [42.01, -72.63]},
    }


def test_illinois_reference_exceptions():
    from scripts.national_illinois import SOURCE, table

    data = json.loads((SITE / "premiums/IL2027.json").read_bytes())
    assert data["source"] == SOURCE
    counties = data["counties"]
    assert len(counties) == 102
    assert sum(len(c["issuers"]) == 3 for c in counties.values()) == 20
    assert counties["17111"]["rates"] == [[33079 * 12, 54439 * 12, 46460 * 12]]
    assert counties["17097"]["rates"] == [
        [33079 * 12, 48654 * 12, 42864 * 12, 48079 * 12]
    ]
    assert counties["17177"]["issuers"] == [
        "HCSC",
        "MercyCare",
        "MercyCare",
        "MercyCare",
    ]
    assert counties["17049"]["rates"][0][0] == 53718 * 12
    # One merged rating-area label, two distinct 2027 offers.
    sample = """Old $120.01 HCSC2a $333.89
    Rating Area 2 Old $333.30 United2b $447.06
    Notes: 2a. In one county (Lake). 2b. In one county (McHenry)."""
    assert table(
        sample,
        [2, 2],
        {"lake": "17097", "mchenry": "17111"},
        {"17097": "2", "17111": "2"},
    ) == {
        "17097": (33389, "HCSC"),
        "17111": (44706, "United"),
    }


def test_marketplace_participation_guides():
    from scripts.national_carriers import KY, VA, kentucky, virginia_areas
    from scripts.national_premiums import normalize

    ky = json.loads((SITE / "premiums/KY2027.json").read_bytes())
    assert ky["carrierSource"] == KY
    index = json.loads((SITE / "data/KY.json").read_bytes())
    names = {normalize(v[0]): k for k, v in index.items()}
    carriers = kentucky(names)
    assert carriers == {k: v["carriers"] for k, v in ky["counties"].items()}
    assert len(carriers[names["bourbon"]]) == 1
    assert "Transition" in carriers[names["bourbon"]][0]["network"]
    assert len(carriers[names["adair"]]) == 2
    assert "Transition" not in carriers[names["adair"]][0]["network"]
    va = json.loads((SITE / "premiums/VA2027.json").read_bytes())
    assert va["carrierSource"] == VA
    areas = va["counties"]
    assert len(areas) == 133
    assert all(area["carriers"] for area in areas.values())
    assert (
        sum("zips" in offer for area in areas.values() for offer in area["carriers"])
        == 14
    )
    assert (
        sum(
            any("zips" in offer for offer in area["carriers"])
            for area in areas.values()
        )
        == 10
    )
    restrictions = [c["zips"] for c in areas["51059"]["carriers"] if "zips" in c]
    assert list(map(len, restrictions)) == [62, 60, 37]
    assert "20598" in restrictions[0] and "20598" not in restrictions[1]
    assert all("zips" not in c for c in areas["51600"]["carriers"])
    assert list(
        virginia_areas(
            "James City County, Fairfax County (following zip codes only): 22003, 22009 Fairfax City",
            {"jamescity": "51095", "fairfax": "51059", "fairfaxcity": "51600"},
        )
    ) == [("51095", []), ("51059", ["22003", "22009"]), ("51600", [])]


def test_ct_embedded_thresholds():
    import pytest

    from scripts.national_ct import family_thresholds

    schedule = """Individual $2,000 $4,000
Family $4,000 $8,000
Individual $50 $350
Family $100 $700
Individual $8,500 $17,000
Family $17,000 $34,000"""
    assert family_thresholds(schedule, 2000, 50, 8500) == {
        "ded": [[2000, 4000], [50, 100]],
        "max": [[8500, 17000]],
    }
    shared = schedule.replace("$50 ", "N/A ").replace("$100 ", "N/A ")
    assert family_thresholds(shared, 2000, None, 8500)["ded"] == [[2000, 4000]]
    with pytest.raises(ValueError, match="family amounts"):
        family_thresholds(schedule.replace("$100 ", "$150 "), 2000, 50, 8500)
    with pytest.raises(ValueError, match="family schedule"):
        family_thresholds(schedule.split("Family $17")[0], 2000, 50, 8500)


def test_bcbsnm_issued_limits():
    import pytest

    from scripts.national_new_mexico import plan

    raw = """01/01/2027 75605NM0390243-01
    $3,850 Individual / $7,700 Family
    individual deductible until
    $6,850 Individual / $13,700 Family"""
    assert plan(raw, "", 15)["family"] == {
        "ded": [[3850, 7700]],
        "max": [[6850, 13700]],
    }
    for change in (
        raw.replace("7,700", "6,000"),
        raw.replace("2027", "2026"),
        raw.replace("individual deductible until", ""),
    ):
        with pytest.raises(ValueError):
            plan(change, "", 15)
    zero = "01/01/2027 75605NM0390244-99 overall $0 See chart $300 Individual / $600 Family"
    assert plan(zero, "", 42)["family"]["ded"] == [[0, 0]]


def test_nm_retail_filters_year_and_rejects_mixed_pharmacy_tiers():
    import pytest

    from scripts.national_nm_retail import directory, formulary

    def row(pid, year, tier):
        return {
            "plan_id": pid,
            "plan_id_type": "HIOS-PLAN-ID",
            "years": [year],
            "network_tier": tier,
            "quantity_limit": True,
        }

    rows = [row("a", 2027, "PREFERRED"), row("b", 2026, "PREFERRED")]
    drug = {"plans": rows, "drug_name": "TEST  2MG", "rxnorm_id": "001"}
    products = {"a", "b"}
    assert formulary([drug], products) == [
        ["TEST 2MG", "001", [["Tier unknown", "??1", ["a"]]]]
    ]
    store = {
        "type": "FACILITY",
        "facility_name": "Example",
        "addresses": [
            {"state": "NM", "address": "1 Main", "city": "Test", "zip": "87501"}
        ],
        "plans": rows,
    }
    with pytest.raises(ValueError, match="pharmacy tiers"):
        directory([store], products)
    rows.append(row("b", 2027, "NON-PREFERRED"))
    with pytest.raises(ValueError, match="pharmacy tiers"):
        directory([store], products)
    rows[-1]["network_tier"] = "PREFERRED"
    assert directory([store, store], products) == [
        ("Example, 1 Main, Test, 87501", True)
    ]
    other = {**store, "plans": [row(pid, 2027, "NON-PREFERRED") for pid in products]}
    assert directory([store, other], products) == [
        ("Example, 1 Main, Test, 87501", None)
    ]


def test_pharmacy_tiers_separate_market_years_and_conflicts(monkeypatch):
    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    import national_pharmacies as ph
    import national_places as places

    pid = "12345GA0000001"
    levels = {}
    ph.record_level(levels, pid, "NON-PREFERRED")
    ph.record_level(levels, pid + "@27", "preferred")
    ph.record_level(levels, "unknown", "NETWORK")
    ph.record_level(levels, "conflict", "nonpreferred")
    ph.record_level(levels, "conflict", "preferred")
    ph.record_level(levels, "conflict", "preferred")
    row = ["Pharmacy", "Example", "Street", "Town", "30000", "", 0, None]
    sites = {
        "sites": [row, row],
        "matches": [[pid, pid + "@27", "unknown", "conflict"]],
    }
    places.attach_levels(sites, "GA", {("GA", *row[1:6]): levels})
    assert sites["pharmacyLevels"] == [[0, "np-?", [0, 1]]]
    places.attach_levels(sites, "GA", {})
    assert "pharmacyLevels" not in sites


def test_maine_retail_strengths_require_exact_form_release_and_dose():
    from scripts.national_maine_rx import strengths

    ids = {
        "example 20 mg oral tablet": "123",
        "example 20 mg delayed release oral tablet": "456",
    }
    assert strengths("example oral tablet 20 mg, 40 mg", ids) == [
        ["20 mg", "123"],
        ["40 mg", None],
    ]
    assert strengths("example oral tablet delayed release 20 mg", ids) == [
        ["20 mg", "456"]
    ]
    for name in [
        "EXAMPLE ORAL TABLET 20 MG",
        "example oral tablet extended release 20 mg",
        "example oral tablet 20-40 mg",
        "example oral tablet 20 mg/5ml",
        "example oral suspension 20 mg",
    ]:
        assert not strengths(name, ids)
    for name in [
        "example oral capsule 20 mg",
        "example hcl oral tablet 20 mg",
        "example oral tablet 20 mcg",
    ]:
        assert strengths(name, ids)[0][1] is None
    data = json.loads((SITE / "standards/ME2027-retail.json").read_bytes())
    catalog = json.loads((SITE / "rx/products.json").read_bytes())["products"]
    count = 0
    for name, choices in data["choices"].items():
        for dose, code in choices:
            if code is None:
                continue
            product, price, form = catalog[code]
            assert price > 0
            assert dose in name and dose in product.lower()
            assert "oral " + form in name and "[" not in product
            assert ("delayed release" in name) == ("Delayed Release" in product)
            count += 1
    assert count > 700


def test_nm_clear_cost_preserves_tier_when_missing_or_conflicting():
    from scripts.national_nm_retail import add_clear, clear_matches

    ids = {"example sodium 20 mg delayed release oral tablet": "1"}
    products = {"1": ["example 20 MG Delayed Release Oral Tablet", 0.5, "tablet"]}
    row = (
        "example sodium ec tab 20 mg (base equiv) (Example)",
        "1",
        "QL (60 tablets/30 days)",
        45,
    )
    assert clear_matches([row], ids, products) == {"1": row[1:]}
    assert not clear_matches([row, (row[0], "2", "", 20)], ids, products)
    assert not clear_matches([("example sodium tab 20 mg", "1", "", 4)], ids, products)
    rules = [["Tier unknown", "001", ["A"]]]
    for note in ("PA", "BH", "AC, QL", ""):
        assert add_clear(rules, ("1", note, 45), {"A"}) is None
    assert add_clear(rules, row[1:], {"B"}) is None
    assert rules[0][0] == "Tier unknown"
    assert add_clear(rules, row[1:], {"A"}) == 45
    assert rules[0] == ["GENERIC", "001", ["A"]]


def test_blue_retail_continuation_rows():
    import pytest

    from scripts.national_hcsc_retail import schedule

    rows = [
        ["", "Generic drugs", "Retail: Preferred Participating - $5/prescription"],
        ["", "", "Participating - $15/prescription Mail: $30/prescription;"],
        ["", "", "deductible does not apply"],
        ["", "Brand drugs (Preferred)", "30% coinsurance"],
        ["", "Brand drugs (Non-Preferred)", "50% coinsurance"],
        ["", "Specialty drugs", "No Charge after deductible"],
        ["", "Facility fee", "$250/visit"],
    ]
    assert schedule(rows, "TX") == [
        ["$15", "$5"],
        ["30% after deductible"] * 2,
        ["50% after deductible"] * 2,
        ["No Charge after deductible"] * 2,
    ]
    with pytest.raises(ValueError):
        schedule(rows, "MT")
    with pytest.raises(ValueError):
        schedule(rows[:3] + rows[4:], "TX")


def test_illinois_drug_strengths_and_conflicting_rules():
    from scripts.national_il_rx import catalog, strengths

    assert strengths(
        "pantoprazole sodium ec tab 20 mg (base equiv), 40 mg (base equiv)"
    ) == ["pantoprazole sodium ec tab 20 mg", "pantoprazole sodium ec tab 40 mg"]
    assert strengths("a-b tab 1-2 mg, 2-4 mg") == ["a-b tab 1-2 mg, 2-4 mg"]
    rows = catalog(
        {
            "rx27-4T": [
                (70, "example tab 5 mg", 1, "PA"),
                (71, "example tab 5 mg", 2, ""),
            ]
        },
        {},
        {},
    )
    assert rows == [["example tab 5 mg", None, {"rx27-4T": [None, "PA", 70]}]]


def test_asc_only_prices_separate_surgery_center_schedules(tmp_path):
    import duckdb

    from scripts.national_asc import state_rates

    with duckdb.connect() as db:
        db.execute(
            """COPY (
            SELECT * FROM (VALUES
              (1,'45380','CPT','professional','negotiated','SG','24',500),
              (2,'45380','CPT','professional','negotiated','SG','24',500),
              (3,'45380','CPT','professional','negotiated','SG','24',700),
              (4,'45380','CPT','professional','negotiated','','24',100),
              (5,'45380','CPT','professional','negotiated','SG','22',900),
              (6,'45380','CPT','professional','percentage','SG','24',80),
              (7,'45380','CPT','professional','negotiated','SG','24',1200)
            ) t(rate_group_id,billing_code,billing_code_type,billing_class,negotiated_type,modifiers,service_codes,negotiated_rate)
        ) TO ? (FORMAT PARQUET)""",
            [str(tmp_path / "rates.parquet")],
        )
        db.execute(
            "COPY (SELECT range AS rate_group_id FROM range(1,7)) TO ? (FORMAT PARQUET)",
            [str(tmp_path / "rate_providers.parquet")],
        )
    assert state_rates(tmp_path) == {"45380": 600}
    samples = json.loads((SITE / "prices/index.json").read_bytes())["surgeryCenters"]
    assert set(samples) == {"45380", "43239", "43235"}
    for data in samples.values():
        price, n, unit, low, high = data["sample"]
        assert len(set(data["states"])) == n >= 5 and unit == "states"
        assert 0 < low <= price <= high


def test_california_additional_cost_sharing():
    from scripts.national_california import design

    for path in (SITE / "data/CA27").glob("*.json"):
        for p in json.loads(path.read_bytes())["plans"]:
            for suffix, target in {p["design"]: p, **p.get("variants", {})}.items():
                assert (
                    target["benefits"]
                    == design(suffix, p["network"].split()[0])["benefits"]
                )


def test_virginia_carefirst_age_columns():
    import pytest

    from scripts.national_virginia import read_rates

    def page(start):
        rows = ["2027 Northern Virginia Rates"]
        for index, age in enumerate(["0-14", *map(str, range(15, 65)), "65+**"]):
            amounts = [f"${start + i:,}.{min(index, 50):02}" for i in range(6)]
            rows.append(" ".join([age, *amounts]))
        return "\n".join(rows)

    document = page(200) + "\f" + page(1000)
    bands = read_rates(document)
    assert len(bands) == 12
    assert bands[0][0] == 20000 and bands[11][-1] == 100550
    with pytest.raises(ValueError):
        read_rates(document.replace("17 $", "19 $"))
    with pytest.raises(ValueError):
        read_rates(page(200))


def test_kentucky_exchange_variants():
    import pytest

    from scripts.national_ambetter_exchange import VARIANTS, charges
    from scripts.national_kentucky import HASHES

    data = json.loads((SITE / "standards/KY2027.json").read_bytes())
    plans = {p["id"]: p for p in data["plans"]}
    assert plans.keys() == HASHES.keys() and len(plans) == 58
    for pid, p in plans.items():
        assert p["variant"] == VARIANTS[pid[-2:]]
        assert p["source"].endswith("/2027/" + pid + ".pdf")
        assert p["benefits"]["Eligible preventive care"] == "No Charge"
        assert p["benefits"]["Virtual 24/7 primary care"] == "No Charge"
        assert p["benefits"]["Physical therapy"] == p["benefits"]["Primary care"]
        if p["dental"]:
            pair = plans[pid.replace("KY003", "KY002").replace("0013-", "0006-")]
            assert all(
                p[key] == pair[key] for key in ["benefits", "max", "ded", "family"]
            )
    with pytest.raises(ValueError):
        charges("No charge " * 35, 1000)
    assert (
        plans["72001KY0020015-01"]["benefits"]["Preferred brand drugs"]
        == "$30 after deductible"
    )
    assert plans["72001KY0020015-05"]["benefits"]["Preferred brand drugs"] == "$20"


def test_illinois_ambetter_areas_and_designs():
    import pytest

    from scripts.national_il_ambetter import HASHES, combine

    directory = json.loads((SITE / "standards/IL2027.json").read_bytes())["counties"]
    assert sum(a["ambetter"] for a in directory.values()) == 46
    assert directory["17001"]["ambetter"] and directory["17031"]["ambetter"]
    assert not directory["17111"]["ambetter"]
    plans = json.loads((SITE / "standards/IL2027-ambetter.json").read_bytes())["plans"]
    ids = set()
    for p in plans:
        for pid, link in [[p["id"], p["source"]], *p["also"]]:
            assert pid not in ids and link.endswith("/" + pid + ".pdf")
            assert pid.startswith("27833IL015") == p["dental"]
            ids.add(pid)
    assert ids == HASHES.keys() and len(ids) == 64
    assert len(plans) == 42
    assert sum(p["variant"] == "Base" for p in plans) == 15
    p = plans[0]
    with pytest.raises(ValueError, match="differing terms"):
        combine([p, {**p, "max": [500]}])


def test_ambetter_network_match():
    from collections import Counter

    from scripts.national_ambetter_network import PRODUCTS, locations, pack

    address = {"address": "101 MAIN", "state": "IL", "zip": "60601-1234"}
    plans = [
        {"plan_id": pid, "plan_id_type": "HIOS-PLAN-ID", "years": [2027]}
        for pid in PRODUCTS["IL"]
    ]
    record = {
        "npi": "1234567890",
        "addresses": [address],
        "plans": plans,
        "type": "INDIVIDUAL",
        "name": {"last": "Test"},
        "accepting": "accepting",
        "last_updated_on": "2026-12-11",
    }
    counts = Counter()

    def matches(**changes):
        return list(locations(record | changes, {("IL", "60601"): "17031"}, counts))

    [(fips, key, entry)] = matches()
    assert fips == "17031"
    assert pack({key: entry})["rows"] == [[0, "Test", 0, "1234567890", 0, 1]]
    assert not matches(plans=plans[:-1])
    assert any(key[2] == len(plans) - 1 for key in counts)
    assert not matches(plans=[p | {"years": [2026]} for p in plans])
    assert not matches(addresses=[address | {"address": ""}])
    assert not matches(npi="bad")


def test_ambetter_network_areas():
    from scripts.national_ambetter_network import service_areas as network_areas

    root = SITE / "standards/ambetter-network"
    areas = network_areas()
    assert len(areas) == 154
    assert {file.stem for file in root.glob("*.json")} == set(areas)
    for fips in areas:
        data = json.loads((root / (fips + ".json")).read_bytes())
        assert data["rows"]
        assert len(set(map(tuple, data["rows"]))) == len(data["rows"])
        for cat, name, site, npi, updated, *status in data["rows"]:
            assert name and re.fullmatch(r"[0-9]{10}", npi)
            assert data["dates"][updated]
            kind = data["categories"][cat][0]
            if status:
                assert kind == "Clinician" and status in ([1], [-1], [2])
            street, _, zipcode, phone = data["sites"][site]
            assert street and re.fullmatch(r"[0-9]{5}", zipcode)
            assert not phone or re.fullmatch(r"[0-9]{10}", phone)


def test_hcsc_medical_roster(tmp_path, monkeypatch):
    import pytest

    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    import national_clinicians as clinicians

    for state, count in [("mt", 2), ("ok", 4), ("tx", 104)]:
        files = [url for url in clinicians.URLS if f"www.bcbs{state}.com/" in url]
        assert len(set(files)) == len(files) == count
        assert all("medical_provider_INDIVIDUAL" in url for url in files)
        (tmp_path / f"index_{state}.json").write_text(
            json.dumps({"provider_urls": files + ["dental_provider"]})
        )
    assert len(clinicians.hcsc_sources(tmp_path)) == 110
    (tmp_path / "index_tx.json").write_text(json.dumps({"provider_urls": files[:-1]}))
    with pytest.raises(ValueError, match="TX"):
        clinicians.hcsc_sources(tmp_path)

    import national_facilities as fac

    for category, roster, count in [
        ("GROUP", fac.GROUPS, 22),
        ("FACILITY", fac.EXTRA, 13),
    ]:
        for state in ("il", "mt", "ok", "tx"):
            files = [url for url in roster if f"www.bcbs{state}.com/" in url]
            (tmp_path / f"index_{state}.json").write_text(
                json.dumps({"provider_urls": files + ["medical_provider_INDIVIDUAL"]})
            )
        assert (
            len(clinicians.hcsc_sources(tmp_path, category=category, roster=roster))
            == count
        )
        (tmp_path / "index_il.json").write_text(json.dumps({"provider_urls": []}))
        with pytest.raises(ValueError, match="IL"):
            clinicians.hcsc_sources(tmp_path, category=category, roster=roster)


def test_hcsc_clinician_plans_are_local():
    for state, pid, fips in [
        ("MT", "30751MT0550038", "30111"),
        ("OK", "87571OK0350089", "40143"),
        ("TX", "33602TX0460563", "48201"),
    ]:
        areas = json.loads((SITE / "data" / f"{state}.json").read_bytes())
        for county, (_, _, catalog) in areas.items():
            data = json.loads((SITE / "places" / county / "index.json").read_bytes())
            listed = {key for group in data["matches"] for key in group}
            plans = json.loads(
                (SITE / "data" / state / f"{catalog}.json").read_bytes()
            )["plans"]
            assert listed <= {p["id"] for p in plans}
            if county == fips:
                assert pid in listed


def test_clinician_match_requires_year_state_and_street(tmp_path, monkeypatch):
    import csv
    import gzip

    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    import national_clinicians as clinicians

    pid = "33602TX0460563"
    other = "87571OK0350089"
    path = tmp_path / "roster.json"
    person = {
        "npi": "1234567890",
        "name": {"last": "Test"},
        "addresses": [
            {"address": "1 MAIN ST", "state": "TX", "zip": "77002-1234"},
            {"address": "", "state": "TX", "zip": "77002"},
        ],
        "plans": [
            {"plan_id": pid, "years": [2026]},
            {"plan_id": other, "years": [2027]},
        ],
    }
    path.write_text(json.dumps([person]))
    clinicians.extract(path, {pid: 2027, other: 2027}, {}, "one")
    out = path.with_suffix(".years.csv.gz")
    with gzip.open(out, "rt") as f:
        assert not list(csv.reader(f))
    person["plans"][0]["years"].append(2027)
    path.write_text(json.dumps([person]))
    clinicians.extract(path, {pid: 2027, other: 2027}, {}, "two")
    with gzip.open(out, "rt") as f:
        assert list(csv.reader(f)) == [
            ["1234567890", "77002", street, pid] for street in ("1MAINST", "1 MAIN ST")
        ]


def test_shared_directory_sources(monkeypatch, tmp_path):
    import csv
    import gzip

    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    import national_clinicians as clinicians
    import national_facilities as fac
    import national_pharmacies as ph

    sources = clinicians.MIXED_SOURCES
    assert len(sources) == len(set(sources)) == 217
    assert set(sources) <= ph.MIXED
    assert set(sources).isdisjoint(ph.SOURCES)
    assert {ph.filename(tmp_path / "providers", url) for url in sources} <= set(
        fac.inputs(tmp_path)
    )
    pid = "73107SC0010001"
    row = {
        "name": {"last": "Example"},
        "npi": "1234567890",
        "plans": [{"plan_id": pid, "years": [2027]}],
        "addresses": [
            {
                "address": "Downtown Practice",
                "address_2": "120 Main St",
                "state": "SC",
                "zip": "29485",
            }
        ],
    }
    path = tmp_path / "feed.json"
    path.write_text(json.dumps([row]))
    clinicians.extract(path, {pid: 2027}, {}, "sample")
    clinicians.extract(path, {pid: 2027}, {}, "sample", street_field="address_2")
    with gzip.open(path.with_suffix(".years.csv.gz"), "rt") as f:
        assert list(csv.reader(f)) == [
            ["1234567890", "29485", key, pid] for key in ("120MAINST", "120 MAIN ST")
        ]


def test_mixed_directory_market_years():
    for fips, pid in [
        ("04013", "85533AZ0010001"),
        ("48201", "34826TX0010001"),
        ("49035", "98113UT0010001"),
        ("33017", "13219NH0010001"),
        ("10005", "76168DE0690001"),
        ("15009", "60612HI0110006"),
        ("08123", "55584CO0030001"),
        ("09015", "86545CT1230005"),
        ("23031", "48396ME0710071"),
    ]:
        index = json.loads((SITE / "places" / fips / "index.json").read_bytes())
        assert any(pid in group for group in index["matches"])


def test_wellsense_directory_preserves_plan_across_services():
    pid = "13219NH0010001"
    for path, category, expected in [
        ("33017.json", "Pharmacy", "30 GRAPEVINE DR"),
        ("33017/facilities.json", "Community health center", "311 Route 108"),
    ]:
        data = json.loads((SITE / "places" / path).read_bytes())
        assert any(
            r[0] == category
            and r[2] == expected
            and isinstance(r[6], int)
            and pid in data["matches"][r[6]]
            for r in data["sites"]
        )


def test_jefferson_marketplace_drug_rules():
    from scripts.national_jefferson_rx import FORMULARY

    root = SITE / "rx/2027"
    mapping = json.loads((root / "PA.json").read_text())
    keys = [
        key for pid, key in mapping.items() if pid.startswith(("19702PA", "93909PA"))
    ]
    assert len(keys) == 16 and len(set(keys)) == 1
    data = json.loads((root / (keys[0] + ".json")).read_text())
    assert data["sources"] == [FORMULARY] and len(data["rows"]) == 3693
    drugs = {name: (data["rules"][i], code) for name, i, code in data["rows"]}
    assert drugs["pantoprazole sodium 20 mg tab dr"] == (
        ["Tier 2 · Generic", "001", "Limit 60 / 30 days · PDF page 91"],
        "251872",
    )
    assert drugs["pantoprazole sodium 40 mg tab dr"][1] == "314200"
    assert drugs["dexlansoprazole 30 mg cap dr"][0][1] == "011"
    assert drugs["OZEMPIC (2 MG/DOSE)"][0][1] == "101"
    rule, _ = drugs["TRETINOIN MICROSPHERE (0.04 % GEL, 0.1 % GEL)"]
    assert rule[1] == "?00" and "age 35 and older" in rule[2]


def test_price_contact_evidence(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    import duckdb
    import national_contacts as contacts

    row = [""] * 40
    row[0], row[1], row[4] = "1234567890", "2", "Test Clinic, Inc."
    row[28:30] = ["10 Oak Ave", "Suite 101"]
    row[34] = "+1 (303) 555-0101"
    assert contacts.organization(row)[-2:] == ("10 Oak Ave Suite 101", "3035550101")
    row[1] = "1"
    assert contacts.organization(row) is None
    row[1] = "2"
    row[39] = "2026-01-01"
    assert contacts.organization(row) is None
    row[39] = ""
    row[28] = "PO Box 123"
    assert contacts.organization(row)[-2] == ""

    for file, sql in {
        "providers": "select npi, 'Test Clinic Inc' as business_name from range(1,6) t(npi)",
        "npi": "select npi,'12345' as county,'City' as city, case when npi=3 then '02111' when npi>3 then '02112' else '02110' end as postal from range(1,6) t(npi)",
        "organizations": """select * from (values
            (1,'Test Clinic Inc',null,'Oak St','3035550100'),
            (2,'Test Clinic Inc',null,'Maple St','3035550101'),
            (3,'Other','Test Clinic, Inc.','Elm St','3035550102'),
            (4,'Test Clinic Inc',null,'Elm St','3035550102'),
            (5,'Other',null,'Elm St','3035550102')
        ) t(npi,legal,alias,street,phone)""",
    }.items():
        duckdb.execute(
            f"copy ({sql}) to ? (format parquet)", [str(tmp_path / (file + ".parquet"))]
        )
    lookup = contacts.contacts(tmp_path, tmp_path, ["12345"])
    assert lookup == {
        ("12345", "Test Clinic Inc", "City", "02111"): ("Elm St", "3035550102")
    }


def test_all_billing_group_contacts():
    root = SITE / "prices"
    codes = json.loads((root / "index.json").read_bytes())["codes"]
    for carrier in ["", "moda", "kaiser"]:
        found = 0
        for path in (root / carrier / "groups").glob("*.json"):
            data = json.loads(path.read_bytes())
            for directory in data.values() if carrier == "kaiser" else [data]:
                for ref, (street, phone) in directory.get("contacts", {}).items():
                    i = int(ref)
                    name, _, _, schedule = directory["rows"][i]
                    assert "DO NOT USE" not in name.upper()
                    assert street and re.fullmatch(r"[2-9]\d{2}[2-9]\d{6}", phone)
                    assert any(
                        i
                        in directory["related"].get(
                            (codes[c] + [None])[2] or codes[c][0], []
                        )
                        for c in directory["schedules"][schedule]
                    )
                    found += 1
        assert found


def test_cambia_individual_medical_networks(monkeypatch):
    import pytest

    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    from national_networks import BASE, ISSUERS, schedules

    prefix = "77969OR"
    issuer = ISSUERS[prefix][0]
    month = "2026-12-01"

    def entry(code, pid):
        return {
            "reporting_plans": [
                {
                    "plan_market_type": "individual",
                    "plan_id_type": "hios",
                    "issuer_name": issuer,
                    "plan_id": pid,
                }
            ],
            "in_network_files": [
                {"location": f"{BASE}{month}_{code}_NonRLRX_in-network-rates.json.gz"}
            ],
        }

    rows = [
        entry("OLHP", prefix + "0000001"),
        entry("ORCN", prefix + "0000002"),
        entry("UTCN", prefix + "0000001"),
        entry("ORCN", "71281WA1350020"),
        entry("ORCN", prefix + "0000003"),
    ]
    rows[-1]["reporting_plans"][0]["plan_market_type"] = "group"
    index = {"reporting_entity_name": issuer, "reporting_structure": rows}
    assert {key: ids for key, url, ids in schedules(index, prefix, month)} == {
        "OLHP": {prefix + "0000001"},
        "ORCN": {prefix + "0000002"},
    }
    rows.append(entry("ORCN", prefix + "0000001"))
    with pytest.raises(ValueError, match="Multiple local networks"):
        list(schedules(index, prefix, month))


def test_county_network_schedules(monkeypatch):
    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    from national_coop_rates import INDEX, PRODUCTS

    root = SITE / "prices/networks"
    catalog = json.loads((root.parent / "index.json").read_bytes())
    assert sorted(p.stem for p in root.glob("*.json")) == catalog["networks"]
    states = {
        county[:2]: path.stem
        for path in (SITE / "data").glob("??.json")
        for county in json.loads(path.read_bytes())
    }
    expected = set()
    for county in catalog["networks"]:
        state = states[county[:2]]
        key = json.loads((SITE / "data" / f"{state}.json").read_bytes())[county][2]
        path = (
            SITE / "data" / state / f"{key}.json"
            if not (SITE / "data" / (state + "27")).is_dir()
            else SITE / "data" / (state + "27") / f"{county}.json"
        )
        local = json.loads(path.read_bytes())["plans"]
        plans = {p["id"] for p in local}
        seen = set()
        for item in json.loads((root / f"{county}.json").read_bytes()):
            eligible_plans=plans
            assert item["prices"] and item["prices"].keys() <= catalog["codes"].keys()
            if item["schedule"].startswith("OSC"):
                assert item["source"].startswith("https://hioscar-cms-tic-us-east-1.s3.amazonaws.com/oscar/negotiated_rates/")
                assert item["carrier"] == "Oscar" and item["networkName"]
                network = item.get("requiredNetwork")
                ids = {p["id"] for p in local if p["id"][:10] in item["products"]
                       and (not network or p.get("network") == network)}
                assert all("oscar" in p["issuer"].lower() for p in local if p["id"] in ids)
                if "networkDirectory" in item:
                    number = item["schedule"][-3:]
                    assert item["networkDirectory"] == f"https://www.hioscar.com/search/?networkId={number}&year=2027"
                    assert item["source"].endswith(f"-{number}-in-network.json")
                    assert network and network != item["networkName"]
                else:
                    assert network == (None if state in {"NJ", "PA"} else item["networkName"])
            elif item["schedule"].startswith("BCBSNE"):
                from national_sparq_rates import NE, NETWORKS
                assert state=="NE" and item["feeSchedule"] and item["issuerNetwork"]
                assert item["index"].startswith(NE) and "?" not in item["index"]
                assert item["requiredNetwork"]==NETWORKS[item["networkName"]]
                ids=set(item["plans"])
                assert ids=={p["id"] for p in local if p["network"]==item["requiredNetwork"]
                             and p["issuer"]=="Blue Cross and Blue Shield of Nebraska" and p["id"].startswith("29678NE")}
            elif item["schedule"].startswith("BCI"):
                from national_bci_rates import NETWORKS as ID_NETWORKS, PAGE as ID_PAGE
                current, prior = ID_NETWORKS[item["networkName"]]
                assert state == "ID" and item["requiredNetwork"] == current
                assert item["index"].startswith(ID_PAGE+"tocs/")
                assert item["source"].startswith(ID_PAGE+"mrfs/")
                assert item["source"].endswith(f"/{item['date']}_BCI_{item['networkName']}_ffs_in-network.json.gz")
                assert item["prices"] == item["related"]
                ids = set(item["plans"])
                assert ids <= {p["id"] for p in local if p["id"].startswith("61589ID236") and p["network"] == current}
                assert not item.get("benchmarkOnly")
            elif item["schedule"].startswith("MCLMI"):
                from national_mclaren_rates import INDEX as MCL_INDEX, SOURCE as MCL_SOURCE
                assert state == "MI" and item["index"] == MCL_INDEX and item["source"] == MCL_SOURCE
                assert item["networkName"] in {"Commercial Contracted","Commercial Rewards"}
                assert item["issuerNetwork"] and item["prices"] == item["related"]
                ids = set(item["plans"])
                assert ids <= {p["id"] for p in local if p["id"].startswith("74917MI002")
                               and p["network"]=="McLaren Health Plan Community"
                               and ("Rewards" in p["name"]) == (item["networkName"]=="Commercial Rewards")}
            elif item["schedule"].startswith("LABLUE"):
                from national_lablue_rates import BASE as LA_BASE, NETWORKS as LA_NETWORKS
                tag = item["schedule"][6:]
                product, network, reference = LA_NETWORKS[tag]
                assert state == "LA" and item["requiredNetwork"] == network
                assert item["networkName"] == reference and item["index"].startswith(LA_BASE+"tocs/")
                assert item["source"].startswith(LA_BASE+"mrfs/")
                assert item["source"].endswith(f"/{item['date']}_bcbsla_{tag}_ffs_in-network.json.gz")
                assert item["prices"] == item["related"]
                ids = set(item["plans"])
                assert ids <= {p["id"] for p in local if p["id"][:10] == product and p["network"] == network}
            elif item["schedule"].startswith("CHP"):
                from national_christus_rates import DIRECTORY as CHP_DIRECTORY, NETWORKS as CHP_NETWORKS
                product, network = CHP_NETWORKS[state]
                assert item["source"] == f"{CHP_DIRECTORY}{item['date']}_chp_{state.lower()}-hix_in-network-rates.json"
                assert item["issuerNetwork"] and item["organizationNpi"] and item["stateExchange"]
                assert item["schedule"] == "CHP"+state and item["networkName"] == f"CHP {state} HIX"
                assert item["requiredNetwork"] == network and item["index"] == CHP_DIRECTORY
                ids = set(item["plans"])
                assert ids == {p["id"] for p in local if p["issuer"] == "CHRISTUS Health Plan"
                               and p["network"] == network and p["type"] == "HMO"
                               and p["id"][:10] == product}
                assert item["prices"] == item["related"]
            elif item["schedule"].startswith("WMK"):
                from national_wellmark_rates import NETWORKS as WM_NETWORKS, BASE as WM_BASE
                n = WM_NETWORKS[item["schedule"]]
                assert state == n.product[5:7]
                assert item["issuerNetwork"] and item["networkName"] == n.header
                assert item["requiredNetwork"] == n.catalog
                assert item["index"].startswith(WM_BASE)
                assert item["source"] == f"{WM_BASE}{item['date']}/inNetworkRates/{item['date']}_WMK_I_PLAN{n.archive}_Wellmark.json.gz"
                ids = set(item["plans"])
                assert ids == {p["id"] for p in local if p["issuer"] == n.issuer
                               and p["network"] == n.catalog and p["type"] == n.kind
                               and p["id"][:10] == n.product}
                assert all(("UnityPoint" in p["name"]) == (item["schedule"]=="WMKUPH")
                           for p in local if p["id"] in ids)
                assert item["prices"] == item["related"]
                assert set(item.get("feeCodes", [])) <= item["prices"].keys()
            elif item["schedule"].startswith("EXC"):
                from national_excellus_rates import BASE as EXC_BASE, HEADER as EXC_HEADER
                assert state == "NY" and item["index"].startswith(EXC_BASE)
                assert item["issuerNetwork"] and item["organizationNpi"]
                assert item["networkName"] == EXC_HEADER
                ids = set(item["plans"])
                archived = json.loads((SITE / "data/NY" / f"{key}.json").read_bytes())["plans"]
                previous = {p["id"] for p in archived if p["network"] == "Excellus BCBS EPO" and p["type"] == "EPO"}
                assert ids <= previous and all(pid[:10] in {"78124NY088","78124NY089","78124NY090","78124NY091"} for pid in ids)
                assert all(p["issuer"] == "Excellus" and p["type"] == "EPO" for p in local if p["id"] in ids)
                assert set(item.get("feeCodes", [])) <= item["related"].keys()
                assert item["related"] == item["prices"]
            elif item["schedule"].startswith("BSCA"):
                from national_bsca_rates import INDEX as CA_INDEX, NETWORKS as CA_NETWORKS
                kind = item["schedule"][4:]
                header, prior_network = CA_NETWORKS[kind]
                assert state == "CA" and item["index"] == CA_INDEX
                assert item["networkName"] == header and item["issuerNetwork"]
                archived = json.loads((SITE / "data/CA" / f"{key}.json").read_bytes())["plans"]
                names = {p["id"]: p["name"] for p in archived
                         if p["id"].startswith("70285CA") and p["network"] == prior_network}
                ids = set(item["plans"])
                assert ids == {p["id"] for p in local if p["type"] == kind
                               and p["issuer"] == "Blue Shield " + kind and names.get(p["id"]) == p["name"]}
                assert not any(pid.startswith("70285CA775") for pid in ids)
                assert set(item.get("feeCodes", [])) <= item["related"].keys()
                assert item["related"] == item["prices"]
            elif item["schedule"].startswith("MVP"):
                from national_sparq_rates import MVP
                assert state in {"VT","NY"} and item["index"]==MVP+"latest_metadata.json"
                assert item["individualNpi"] and not item.get("feeSchedule")
                assert set(item.get("feeCodes",[])) <= item["related"].keys()
                assert item["related"] == item["prices"]
                ids=set(item["plans"])
                assert item["schedule"][3:] in ids
                archived=json.loads((SITE / "data" / state / f"{key}.json").read_bytes())["plans"]
                eligible_plans={p["id"] for p in archived if p["issuer"]=="MVP Health Plan, Inc."}
                assert all(p["issuer"]=="MVP Health Care" for p in local if p["id"] in ids)
                if state=="VT": assert not ids & plans
            elif item["schedule"].startswith("BCBSMI"):
                from national_michigan_rates import INDEX as MI_INDEX, NETWORKS
                issuer, name, _, family, header, network = NETWORKS[item["schedule"][6:]]
                assert state == "MI" and item["index"] == MI_INDEX
                assert item["issuerNetwork"] and item["registryFallback"]
                assert item["source"].endswith(family+".json.gz")
                assert item["networkName"] == header and item["requiredNetwork"] == network
                ids = set(item["plans"])
                assert all(p["id"].startswith(issuer+"MI") and p["type"] == name[:3]
                           and p["network"] == network for p in local if p["id"] in ids)
            elif item["schedule"].startswith("BCBSTN"):
                from national_tennessee_rates import PRODUCT, ROOT
                letter = item["schedule"][-1]
                assert state == "TN" and letter in "ES" and item["products"] == [PRODUCT]
                assert item["index"].startswith(ROOT+"TCR_TOC_Output/NON-ASO/")
                assert item["source"].startswith(ROOT+"TCR_Output_JSON/B"+letter+"01/")
                assert item["networkName"] == "B"+letter+"01" and item["parts"] > 0
                assert item["requiredNetwork"] == "Network "+letter
                ids = {p["id"] for p in local if p["id"].startswith(PRODUCT)
                       and p["network"] == item["requiredNetwork"]}
                assert all(p["issuer"] == "BlueCross BlueShield of Tennessee" for p in local if p["id"] in ids)
            elif item["schedule"].startswith("FLBLUE"):
                from national_florida_rates import BASE, INDEX as FL_INDEX, NETWORKS
                tag = item["schedule"][6:]
                name, network = NETWORKS[tag]
                assert state == "FL" and item["index"] == FL_INDEX
                assert item["source"] == BASE + "inn/FloridaBlue_" + tag + "_in-network-rates.json.gz"
                assert item["networkName"].lower() == name.lower() and item["requiredNetwork"] == network
                ids = {p["id"] for p in local if p["id"][:10] in item["products"]}
                assert all(p["network"] == network and p["name"].startswith(name+" ")
                           and p["issuer"].startswith("Florida Blue") for p in local if p["id"] in ids)
            elif item["schedule"].startswith("BCBSNC"):
                from national_bcbsnc_rates import INDEX as NC_INDEX, NETWORKS, ROOT
                product = "11512NC" + item["schedule"][-3:]
                family, header, network = NETWORKS[product]
                assert state == "NC" and item["index"].startswith(NC_INDEX)
                assert item["source"].startswith(ROOT) and family in item["source"]
                assert item["networkName"] == header and item["requiredNetwork"] == network
                ids = set(item["plans"])
                assert all(pid.startswith(product) for pid in ids)
                assert all(p["network"] == network for p in local if p["id"] in ids)
            elif item["schedule"].startswith("HCSC"):
                from national_hcsc_rates import MARKETS
                assert item["index"].startswith("https://app0004702110a5prdnc868.blob.core.windows.net/toc/")
                assert item["requiredNetwork"] == MARKETS[state][1][item["networkName"]]
                ids = {p["id"] for p in local if p["id"][:10] in item["products"]
                       and p["network"] == item["requiredNetwork"]}
                assert all(p["issuer"].lower().startswith(("blue cross", "bcbs", "bluecross"))
                           for p in local if p["id"] in ids)
            elif item["schedule"].startswith("AVERA"):
                from national_avera_rates import MARKETS, PAGE
                family = item["networkName"]
                prefix, network = MARKETS[state, family]
                assert item["issuerNetwork"] and item["requiredNetwork"] == network
                assert item["source"].startswith(PAGE + "InNetwork/")
                ids = set(item["plans"])
                assert ids == {p["id"] for p in local if p["issuer"] == "Avera Health Plans"
                               and p["network"] == network and p["id"].startswith(prefix)
                               and p["name"].startswith(family + " ")}
            elif item["schedule"] == "PREMERAAK":
                from national_premera_rates import PREMERA_METADATA_URL, PREMERA_MRF_BASE, NETWORK as LEGACY
                assert state == "AK" and item["source"].startswith(PREMERA_MRF_BASE) and "_valpmak-root_" in item["source"]
                assert item["requiredNetwork"] == item["networkName"] == LEGACY
                assert item["index"] == PREMERA_METADATA_URL
                ids = set(item["plans"])
                assert all(pid.startswith("38344AK") for pid in ids)
                assert all(p["network"] == LEGACY and p["type"] == "PPO" for p in local if p["id"] in ids)
            elif item["schedule"].startswith("UPMC"):
                from national_upmc_rates import ROOT as PA_ROOT, NETWORKS as PA_NETWORKS
                from national_uhc_rates import FACILITY
                label=item["schedule"][4:].title()
                product, prefix, header=PA_NETWORKS[label]
                assert state=="PA" and item["index"].startswith(PA_ROOT+"table-of-contents/")
                assert item["source"].startswith(PA_ROOT) and item["networkName"]==header
                assert item["outpatientVerified"] and item["facilityOnly"]
                assert item["prices"].keys() <= FACILITY.keys() and item["related"]==item["prices"]
                ids=set(item["plans"])
                assert all(pid.startswith(product) for pid in ids)
                archived=json.loads((SITE / "data" / state / f"{key}.json").read_bytes())["plans"]
                assert not ids & plans
                eligible_plans={p["id"] for p in archived}
                assert all(p["network"].startswith(prefix) and p["issuer"]=="UPMC Health Options, Inc." for p in archived if p["id"] in ids)
            elif item["schedule"].startswith("UHC"):
                from national_uhc_rates import FACILITY, INPATIENT, ROOT, provider_network
                admission = item.get("inpatientVerified", False)
                assert item["source"].startswith(ROOT) and item["schedule"] == "UHC" + state + ("DRG" if admission else "")
                assert item["networkName"] == provider_network(state)
                assert item["facilityOnly"] and admission != item.get("outpatientVerified", False)
                assert item["prices"].keys() <= (INPATIENT.keys() if admission else FACILITY.keys() - INPATIENT.keys())
                assert item["related"] == item["prices"]
                archived = json.loads((SITE / "data" / state / f"{key}.json").read_bytes())["plans"]
                ids = {p["id"] for p in archived if p["id"][:10] in item["products"]
                       and p["network"] == item["requiredNetwork"]}
                eligible_plans = {p["id"] for p in archived}
                assert {pid[:10] for pid in ids} == set(item["products"])
                assert all(p["issuer"].startswith("UnitedHealthcare") or (state == "NY" and p["issuer"] == "UHC")
                           for p in archived if p["id"] in ids)
                if state in {"NY","GA"}:
                    assert not any(p["id"][:10] in item["products"] and p["network"] == item["requiredNetwork"]
                                   for p in local)
            elif item["schedule"].startswith("ARBLUE"):
                from national_arkansas_rates import INDEX as AR_INDEX, PRODUCTS as AR_PRODUCTS, NETWORK as AR_PPO
                product, = item["products"]
                file_key, prefix, _, _, name = AR_PRODUCTS[product]
                assert state == "AR" and item["schedule"] == "ARBLUE" + prefix
                assert item["index"] == AR_INDEX + file_key + "_hii_arkbluecross_index"
                assert item["feeSchedule"] and item["parts"] > 0
                assert item["networkName"] == AR_PPO.upper() and item["requiredNetwork"] == AR_PPO
                ids = {p["id"] for p in local if p["id"][:10] == product and p["network"] == AR_PPO}
                assert all(p["issuer"] == name for p in local if p["id"] in ids)
            elif item["schedule"].startswith("ALLIANT"):
                from national_alliant_rates import BASE, NETWORKS
                tag = item["schedule"][9:].lower()
                network, header, products = NETWORKS[tag]
                assert item["unspecifiedPlace"] and item["schedule"][7:9] == state and item["requiredNetwork"] == network
                assert item["networkName"] == header and item["index"].startswith(BASE)
                assert item["source"] == BASE + item["date"] + "_alliant-health-plans_in-network-rates-individual_" + tag + ".json"
                ids = set(item["plans"])
                assert all(pid[:10] in products for pid in ids)
                assert all(p["network"] == network for p in local if p["id"] in ids)
            elif item["schedule"].startswith("WPE"):
                from national_wellpoint_rates import ROOT, medical_file, plan_match
                assert item["schedule"] == "WPE" + state
                assert item["index"] == ROOT + item["date"] + "_wellpoint_index.json.gz"
                assert item["source"] == medical_file(state)
                assert item["networkName"] == state + " HIX Individual Network"
                assert item["organizationNpi"] and item["individualNpi"] and item["feeSchedule"]
                ids = set(item["plans"])
                assert all(plan_match(p, state) for p in local if p["id"] in ids)
            elif item["schedule"].startswith("ANT"):
                from national_anthem_rates import MARKETS, ROOT, links, plan_match
                code = next(k for k in MARKETS if k.replace("_", "") == item["schedule"][3:])
                assert state == code[:2] and item["networkName"] == MARKETS[code][-1]
                assert item["organizationNpi"] and item["individualNpi"] and item["feeSchedule"]
                assert item["index"].startswith(ROOT) and item["parts"] == len(links(code))
                ids = set(item["plans"])
                assert all(plan_match(p, code) for p in local if p["id"] in ids)
                if code == "OH_PATHWAY":
                    assert item["parts"] == 3 and item["networkName"] == "Pathway HMO"
                    assert all(p["issuer"] == "Anthem Blue Cross and Blue Shield"
                               and p["network"].startswith("Pathway X HMO") for p in local if p["id"] in ids)
                    if item["date"] == "2026-12-01":
                        assert "29276OH0970003" not in ids
            elif item["schedule"].startswith("HPART"):
                from national_partner_rates import HP, NETWORKS
                assert item["source"].startswith(HP) and state in {"MN", "WI"}
                ids = set(item["plans"])
                labels = NETWORKS[item["networkName"].removeprefix("HealthPartners_")]
                assert all(p["issuer"].startswith("HealthPartners") and p["network"] in labels
                           for p in local if p["id"] in ids)
            elif item["schedule"].startswith("BCBSRI"):
                from national_partner_rates import DIRECT, RI, RI_FILES
                header, network, families = DIRECT[item["schedule"][6:]]
                assert state == "RI" and item["source"].startswith(RI_FILES)
                assert item["networkName"] == header and item["issuerNetwork"]
                assert item["requiredNetwork"] == network
                ids = set(item["plans"])
                assert ids == {p["id"] for p in local if p["issuer"] == RI
                               and p["network"] == network and p["name"].startswith(families)}
            elif item["schedule"].startswith("HPHC"):
                from national_northeast_rates import HP_NETWORKS
                prefix, labels = HP_NETWORKS[state]
                assert item["requiredNetwork"] == labels[item["networkName"]]
                assert item["issuerNetwork"] and item["feeSchedule"]
                ids = set(item["plans"])
                assert ids == {p["id"] for p in local if p["id"].startswith(prefix + state)
                               and p["network"] == item["requiredNetwork"] and p["issuer"].startswith("Harvard Pilgrim")}
            elif item["schedule"] == "FIDNY":
                assert state == "NY" and item["carrier"] == "Fidelis Care"
                ids = {p["id"] for p in local if p["id"][:10] in item["products"]}
                assert all(pid.startswith("25303NY") for pid in ids)
            elif item["schedule"].startswith("CIG"):
                assert item["index"] == "https://www.cigna.com/static/mrf/latest.json"
                assert item["feeSchedule"] and "Fee schedule" in item["carrier"]
                ids = set(item["plans"])
                assert all("cigna" in p["issuer"].lower() for p in local if p["id"] in ids)
            elif state == "PA":
                assert item["derived"] and item["schedule"] == "PADS"
                assert item["carrier"] == "Highmark PA ACA Select · Derived estimate"
                ids = {p["id"] for p in local if p["id"][:10] in item["products"]}
                assert all(
                    p["name"].startswith("my Direct Blue ")
                    and p["issuer"] == "Highmark Inc."
                    and p["type"] == "EPO"
                    for p in local
                    if p["id"] in ids
                )
            elif state in {"WV", "DE"}:
                assert item["derived"] and item["schedule"] == state + "PP"
                assert item["carrier"] == f"Highmark {state} PPO · Derived estimate"
                assert item["requiredNetwork"] == f"Highmark {state} PPO"
                assert item["index"].startswith("https://mrfdata.hmhs.com/files/")
                ids = {
                    p["id"] for p in local if p["network"] == item["requiredNetwork"]
                }
                assert set(item["products"]) == {pid[:10] for pid in ids}
            elif item["schedule"].startswith("MH"):
                assert item["index"].startswith(INDEX) and item["parts"] > 0
                ids = set(item["plans"])
                for pid in ids:
                    code, network = PRODUCTS[pid[:10]]
                    assert item["schedule"].startswith(code)
                    assert pid[5:7] == state
                    assert item["requiredNetwork"] == network
                    assert any(
                        p["id"] == pid and p["network"] == network for p in local
                    )
            elif state == "ND":
                assert item["index"].startswith(
                    "https://mrfdata.hmhs.com/files/320/nd/inbound/local/"
                )
                product, network = {
                    "NDTR": ("37160ND248", "Tiered Network- Trinity"),
                    "NDAL": ("37160ND248", "Tiered Network- Altru"),
                    "NDPP": ("37160ND241", "Preferred Blue PPO-National"),
                }[item["schedule"]]
                assert (
                    item["products"] == [product] and item["requiredNetwork"] == network
                )
                ids = {
                    p["id"]
                    for p in local
                    if p["id"].startswith(product) and p["network"] == network
                }
            elif state == "WY":
                assert item["index"].startswith(
                    "https://mrfdata.hmhs.com/files/460/wy/inbound/local/"
                )
                assert item["parts"] > 0 and "plans" not in item
                assert set(item["products"]) == {"11269WY007", "11269WY017"}
                ids = {pid for pid in plans if pid[:10] in item["products"]}
            else:
                assert item["source"].endswith(
                    f"_{item['schedule']}_NonRLRX_in-network-rates.json.gz"
                )
                assert item["index"].startswith(
                    "https://tic-mrf.regence.com/mrf/current/"
                )
                if state == "ID":
                    from national_networks import IDAHO, idaho_matches
                    header, network, kind = IDAHO[item["schedule"]]
                    assert item["networkName"] == header
                    archived = json.loads((SITE / "data" / state / f"{key}.json").read_bytes())["plans"]
                    eligible_plans = {p["id"] for p in archived
                                      if p["issuer"] == "Regence BlueShield of Idaho"
                                      and p["network"] == network and p["type"] == kind}
                    current = set(idaho_matches(local)) if item["schedule"] == "IDCN" else set()
                    assert current == set(item["plans"]) & plans
                    assert bool(current) == bool(item.get("issuerNetwork"))
                    assert item["planNetworks"] == {
                        pid: "ICON" if pid in current else network for pid in item["plans"]
                    }
                    assert set(item["plans"]) & eligible_plans
                    eligible_plans |= current
                ids = set(item["plans"])
            assert ids and ids <= eligible_plans and not seen & ids
            seen.update(ids)
            groups = root / "groups" / item["schedule"] / f"{county}.json"
            expected.add(groups)
            check_specialties(item, json.loads(groups.read_bytes()), catalog["codes"])
    assert expected == set((root / "groups").glob("*/*.json"))


def test_wyoming_parts(monkeypatch):
    import pytest

    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    from national_hmhs import WY, parts

    day = "2026-11-25"
    links = [
        {"location": f"{WY.base}{day}_000005303_in-network-rates_{i:02}_of_02.json.gz"}
        for i in (1, 2)
    ]
    plan = {
        "issuer_name": WY.issuer,
        "plan_id": "11269WY007",
        "plan_id_type": "hios",
        "plan_market_type": "individual",
    }
    index = {
        "reporting_entity_name": WY.issuer,
        "last_updated_on": day,
        "reporting_structure": [
            {
                "reporting_plans": [
                    plan,
                    {**plan, "plan_id": "11269WY025", "plan_market_type": "group"},
                ],
                "in_network_files": links,
            }
        ],
    }
    assert parts(index, WY) == ([x["location"] for x in links], {"11269WY007"})
    links.pop()
    with pytest.raises(ValueError, match="Missing BlueSelect"):
        parts(index, WY)


def test_multipart_rate_links(tmp_path, monkeypatch):
    import duckdb

    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    from national_hmhs import merge

    for i in range(2):
        folder = tmp_path / str(i)
        folder.mkdir()
        for table, columns in [
            ("providers", f"1 provider_group_id, {i} npi"),
            ("rates", f"1 rate_group_id, {i} amount"),
            ("rate_providers", "1 provider_group_id, 1 rate_group_id"),
        ]:
            duckdb.execute(
                f"COPY (SELECT {columns}) TO ? (FORMAT PARQUET)",
                [str(folder / f"{table}.parquet")],
            )
    merge(tmp_path)
    assert duckdb.execute(
        """SELECT npi,amount FROM read_parquet(?) JOIN read_parquet(?) USING(provider_group_id) JOIN read_parquet(?) USING(rate_group_id) ORDER BY npi""",
        [
            str(tmp_path / f"{t}.parquet")
            for t in ("providers", "rate_providers", "rates")
        ],
    ).fetchall() == [(0, 0), (1, 1)]


def test_dakotablue_network_identity(tmp_path, monkeypatch):
    import gzip

    import pytest

    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    from national_hmhs import NETWORKS, check_network, parts

    altru = next(n for n in NETWORKS if n.code == "NDAL")
    day = "2026-11-25"
    link = f"{altru.base}{day}_000005233_in-network-rates_01_of_01.json.gz"
    plan = {
        "plan_market_type": "individual",
        "plan_id_type": "hios",
        "plan_id": "37160ND248",
        "issuer_name": altru.issuer,
        "plan_name": "DakotaBlue Altru:Blue Cross Blue Shield of North Dakota:320000005233",
    }
    index = {
        "reporting_entity_name": altru.issuer,
        "last_updated_on": day,
        "reporting_structure": [
            {
                "reporting_plans": [plan],
                "in_network_files": [
                    {"location": link},
                    {"location": link.replace("5233", "5200")},
                ],
            }
        ],
    }
    assert parts(index, altru) == ([link], {"37160ND248"})
    plan["plan_name"] = plan["plan_name"].replace("Altru", "Trinity")
    with pytest.raises(ValueError, match="Missing DakotaBlue Altru"):
        parts(index, altru)
    path = tmp_path / "mixed.gz"
    with gzip.open(path, "wt") as out:
        json.dump(
            {
                "provider_references": [
                    {"network_name": ["Dakota Blue Altru"]},
                    {"network_name": ["DakotaBlue Trinity"]},
                ],
                "in_network": [],
            },
            out,
        )
    with pytest.raises(ValueError, match="Unexpected network"):
        check_network(path, altru)


def test_healthfirst_formulary_and_leaf_benefits():
    from scripts.national_healthfirst import LIST, PLANS, rule

    mapping = json.loads((SITE / "rx/2027/NY.json").read_bytes())
    ids = {pid for doc in PLANS.values() for pid in doc["plans"]}
    assert len(ids) == 21
    assert {p for p in mapping if p.startswith("91237NY")} == ids
    (key,) = {mapping[pid] for pid in ids}
    data = json.loads((SITE / "rx/2027" / (key + ".json")).read_bytes())
    assert data["year"] == 2027 and data["sources"] == [LIST]
    assert len(data["rows"]) == 3576
    rules = {name: (data["rules"][i], code) for name, i, code in data["rows"]}
    assert rules["pantoprazole sodium ec tab 20 mg (base equiv)"] == (
        ["Tier 1", "000", "PDF page 84"],
        "251872",
    )
    assert rules["febuxostat tab 40 mg"][0][1] == "?10"
    assert rules["MOUNJARO INJ 5MG/0.5"][0][:2] == ["Tier 2 · Medical benefit", "101"]
    assert rule("1", "PA, QL; ST; PA**", 8)[1] == "111"
    plans = {
        p["id"]: p
        for f in (SITE / "data/NY27").glob("*.json")
        for p in json.loads(f.read_bytes())["plans"]
        if p["issuer"] == "Healthfirst"
    }
    assert plans.keys() == ids
    for doc in PLANS.values():
        for pid in doc["plans"]:
            plan = plans[pid]
            assert plan["links"]["Summary of benefits"] == doc["url"]
            assert plan["links"]["Drug list"] == LIST
            assert all(plan["examples"]) and plan["referral"] == "No"
            assert plan["family"]["max"][0][1] == 2 * plan["max"][0]


def test_avmed_and_prime_pharmacy_evidence(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    import national_pharmacies as ph

    avmed = {u for u in ph.RETAIL_DIRECTORIES if "/esi-provider-network" in u}
    assert len(avmed) == 4 and ph.PRIME in ph.SOURCES
    monkeypatch.setattr(ph, "US", tmp_path)
    monkeypatch.setattr(ph, "MIXED", set())
    (tmp_path / "networks").mkdir()
    for url, pid, kind, tier in [
        (min(avmed), "19898FL0340001", "Retail Pharmacy", "PREFERRED"),
        (ph.PRIME, "46944AL0370001", "FACILITY", "TIER-ONE"),
    ]:
        state = pid[5:7]
        folder = tmp_path / "data" / state
        folder.mkdir(parents=True)
        (folder / "plans.json").write_text(
            json.dumps({"year": 2027, "plans": [{"id": pid}]})
        )
        (tmp_path / "pharmacies.csv").write_text(
            f"{state},12345,Example,12 Main St,Example,5555555555,1234567890\n"
        )
        monkeypatch.setattr(ph, "SOURCES", [url])
        for label, street, year, valid in [
            (kind, "12 Main Street", 2027, True),
            (kind, "12 Main Street", 2026, False),
            ("Long-Term Care Facility", "12 Main St", 2027, False),
            (kind, "13 Main St", 2027, url != ph.PRIME),
        ]:
            row = {
                "npi": "1234567890",
                "type": "FACILITY",
                "facility_type": [label],
                "addresses": [
                    {
                        "state": state,
                        "address": street,
                        "zip": "12345",
                        "phone": "5555555555",
                    }
                ],
                "plans": [{"plan_id": pid, "years": [year], "network_tier": tier}],
            }
            ph.filename(tmp_path / "networks", url).write_text(json.dumps([row]))
            ph.build(tmp_path)
            assert json.loads((tmp_path / "listed.json").read_bytes()) == (
                {"1234567890": [pid]} if valid else {}
            )
            assert json.loads((tmp_path / "pharmacy-tiers.json").read_bytes()) == (
                {"1234567890": {pid: "p"}} if valid and url != ph.PRIME else {}
            )


def test_imperial_avmed_and_prime_local_directories():
    for path, pid in [
        ("04013/facilities", "85533AZ0010001"),
        ("12086", "19898FL0340001"),
        ("01073", "46944AL0370001"),
    ]:
        data = json.loads((SITE / "places" / (path + ".json")).read_bytes())
        assert any(
            isinstance(row[6], int)
            and pid in data["matches"][row[6]]
            and ("/" in path or row[0] == "Pharmacy")
            for row in data["sites"]
        )
        if "/" not in path:
            tiers = {
                tier
                for group, mask, indices in data.get("pharmacyLevels", [])
                for plan, tier in zip(data["matches"][group], mask, strict=True)
                if plan == pid and indices and tier != "-"
            }
            assert tiers == ({"p"} if path == "12086" else set())


def test_shared_provider_cache_for_local_groups(tmp_path, monkeypatch):
    import gzip
    import subprocess

    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    import national_facilities as fac
    import national_rx as rx

    url = "https://cmsdocs.bcbsm.com/json/bcbsm/BCBSM_PROVIDERS_CURRYR.json"
    folder = tmp_path / "providers"
    folder.mkdir()
    path = rx.filename(folder, url)
    assert path in set(fac.group_inputs(tmp_path)) & set(fac.inputs(tmp_path))
    assert rx.filename(tmp_path / "networks", url) not in set(
        fac.group_inputs(tmp_path)
    )
    payload = b'[{"type":"GROUP"}]'
    program = subprocess.Popen
    calls = []

    def local_feed(command, **kwargs):
        calls.append(command[-1])
        return program(["printf", "%s", payload], **kwargs)

    monkeypatch.setattr(rx.subprocess, "Popen", local_feed)
    rx.download(folder, url)
    rx.download(folder, url)
    assert calls == [url]
    with gzip.open(path.with_suffix(".json.gz")) as stream:
        assert stream.read() == payload


def test_verified_directories_by_service():
    for county, pid, files in [
        ("12086", "21525FL0020001", ["", "/index", "/facilities"]),
        ("13089", "58081GA0010056@27", ["", "/index", "/facilities"]),
        ("34013", "23818NJ0010001@27", ["", "/index", "/facilities"]),
        ("55025", "94529WI0240019", ["", "/index", "/facilities"]),
        ("19041", "74980IA0070001", ["", "/index", "/facilities"]),
        ("46083", "60536SD0060014", ["", "/index", "/facilities"]),
        ("26077", "29698MI0540594", ["", "/index", "/facilities"]),
        ("26163", "15560MI0350001", ["", "/groups", "/index", "/facilities"]),
        ("22071", "19636LA0220005", ["/groups", "/index"]),
        ("54061", "30882WV0010001", ["/index", "/facilities"]),
        ("38017", "37160ND2410002", [""]),
        ("48201", "11718TX0140016", ["", "/index"]),
    ]:
        for suffix in files:
            data = json.loads(
                (SITE / "places" / (county + suffix + ".json")).read_bytes()
            )
            assert any(pid in group for group in data["matches"])
            if not suffix:
                assert any(
                    row[0] == "Pharmacy"
                    and isinstance(row[6], int)
                    and pid in data["matches"][row[6]]
                    for row in data["sites"]
                )


def test_florida_medical_and_pharmacy_rosters(monkeypatch, tmp_path):
    import pytest

    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    import national_clinicians as cl
    import national_facilities as fac
    import national_pharmacies as ph

    for name, urls in [
        ("florida-blue", cl.FLORIDA_MEDICAL + cl.FLORIDA_RETAIL),
        ("avmed", cl.AVMED_MEDICAL + cl.AVMED_RETAIL),
    ]:
        (tmp_path / (name + "-index.json")).write_text(
            json.dumps({"provider_urls": urls})
        )
    medical = cl.florida_sources(tmp_path)
    assert len(medical) == 65 and medical <= set(fac.GROUPS)
    assert set(cl.FLORIDA_RETAIL) <= ph.GENERIC_SITES
    assert set(cl.FLORIDA_RETAIL + cl.AVMED_RETAIL) <= set(ph.SOURCES)
    assert medical.isdisjoint(ph.SOURCES)
    for name in ["avmed", "florida-blue"]:
        path = tmp_path / (name + "-index.json")
        original = path.read_text()
        path.write_text(
            json.dumps({"provider_urls": json.loads(original)["provider_urls"][:-1]})
        )
        with pytest.raises(ValueError, match="directory changes"):
            cl.florida_sources(tmp_path)
        path.write_text(original)
    for pid in ["16842FL0260003", "30252FL0070001", "19898FL0340001"]:
        for suffix in ["", "/groups", "/index", "/facilities"]:
            d = json.loads(
                (SITE / "places" / ("12086" + suffix + ".json")).read_bytes()
            )
            assert any(pid in ids for ids in d["matches"])


def test_priority_health_exact_address_repair(monkeypatch):
    from io import BytesIO

    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    import national_rx as rx

    original = b'{"address":"6310\xb5ROTHWAY\xb5ST","other":"\xb5"}'
    for url, expected in [
        (
            rx.PRIORITY_DIRECTORY + "21.json",
            b'{"address":"6310 ROTHWAY ST","other":"\xb5"}',
        ),
        ("https://example.org", original),
    ]:
        out = BytesIO()
        rx.copy_directory(BytesIO(original), out, url)
        assert out.getvalue() == expected


def test_avera_rejects_system_address_lists(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    import national_facilities as fac

    path = tmp_path / (next(iter(fac.AVERA_FILES)) + ".json")
    pid = "60536SD0060014"
    postal = {("SD", "57104"): "46099"}
    catalogs = {"46099": (2027, {pid}, "")}
    address = {
        "address": "101 Main St",
        "state": "SD",
        "zip": "57104",
        "city": "Sioux Falls",
    }
    row = {
        "npi": "1234567890",
        "type": "FACILITY",
        "facility_type": ["FACILITY"],
        "facility_name": "Example clinic",
        "addresses": [address],
        "plans": [{"plan_id": pid, "years": [2027]}],
    }
    path.write_text(json.dumps([row]))
    assert len(fac.extract([path], postal, catalogs, set())) == 1
    assert not fac.extract([path], postal, catalogs, {row["npi"]})
    row["addresses"].append(dict(address, address="555 Main St"))
    path.write_text(json.dumps([row]))
    assert not fac.extract([path], postal, catalogs, set())


def test_oscar_and_ghc_directory_changes(tmp_path, monkeypatch):
    import pytest

    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    import national_clinicians as cl
    import national_facilities as fac

    for key, base, count in [("oscar", cl.OSCAR, 35), ("ghc", cl.GHC, 52)]:
        urls = [u for u in cl.MIXED_SOURCES if u.startswith(base)]
        assert len(urls) == count
        (tmp_path / (key + "-index.json")).write_text(
            json.dumps({"provider_urls": urls[::-1]})
        )
    cl.check_mixed_rosters(tmp_path)
    for key in ["ghc", "oscar"]:
        path = tmp_path / (key + "-index.json")
        original = path.read_bytes()
        urls = json.loads(original)["provider_urls"]
        urls[0] = urls[-1]
        path.write_text(json.dumps({"provider_urls": urls}))
        with pytest.raises(ValueError, match=key):
            cl.check_mixed_rosters(tmp_path)
        path.write_bytes(original)

    pid = "94529WI0240019"
    row = {
        "type": "FACILITY",
        "facility_name": "Example clinic",
        "npi": "1234567890",
        "addresses": [
            {"state": "WI", "zip": "53703", "city": "Madison", "address": "500 Main St"}
        ],
        "plans": [{"plan_id": pid, "years": [2027]}],
    }
    postal = {("WI", "53703"): "55025"}
    catalogs = {"55025": (2027, {pid}, "")}
    file = fac.filename(tmp_path, cl.GHC + "provider-51.json")
    for label, expected in [
        ("Primary care clinic, Urgent care", "Urgent care"),
        ("Behavioral health practice, Telehealth only practice", None),
        ("Pharmacy", None),
        ("Hospital, Emergency room", "Hospital"),
    ]:
        file.write_text(json.dumps([dict(row, facility_type=[label])]))
        results = fac.extract([file], postal, catalogs, set())
        assert [site[1][0] for site in results] == ([expected] if expected else [])


def test_excellus_2027_formulary():
    from scripts.national_excellus import LIST

    folder = SITE / "rx/2027"
    mapping = json.loads((folder / "NY.json").read_bytes())
    roster = {
        p["id"]
        for path in (SITE / "data/NY27").glob("*.json")
        for p in json.loads(path.read_bytes())["plans"]
        if p["links"].get("Drug list") == LIST
    }
    assert len(roster) == 45
    (key,) = {mapping[pid] for pid in roster}
    assert {pid for pid, k in mapping.items() if k == key} == roster
    data = json.loads((folder / (key + ".json")).read_bytes())
    assert data["year"] == 2027 and data["sources"] == [LIST]
    assert len(data["rows"]) == 4851
    by_name = {
        name: (i, data["rules"][rule]) for i, (name, rule, _) in enumerate(data["rows"])
    }
    index, rule = by_name["pantoprazole oral tablet,delayed release (dr/ec)"]
    assert rule == ["Tier 1", "001", "Strength unspecified · PDF page 77"]
    assert str(index) not in data["strengths"]
    assert by_name["OZEMPIC"][1][:2] == ["Tier 2 · Preventive list", "101"]
    index, _ = by_name["allopurinol oral tablet 100 mg, 300 mg"]
    assert data["strengths"][str(index)] == [
        ["allopurinol oral tablet 100 mg", "197319"],
        ["allopurinol oral tablet 300 mg", "197320"],
    ]


def test_medica_marketplace_drug_lists():
    from scripts.national_medica import BASE, MARKETS

    for state, (issuer, count, _, counts, _) in MARKETS.items():
        mapping = json.loads((SITE / f"rx/{state}.json").read_bytes())
        keys = [key for pid, key in mapping.items() if pid.startswith(issuer + state)]
        assert len(keys) == count and len(set(keys)) == 1
        data = json.loads((SITE / f"rx/{keys[0]}.json").read_bytes())
        assert len(data["rows"]) == sum(counts)
        assert data["sources"] == [BASE + state + ".pdf"]
        doses = {
            code: data["rules"][data["rows"][int(i)][1]]
            for i, values in data["strengths"].items()
            for _, code in values
            if code
        }
        assert doses["251872"][:2] == ["Tier 2 · Preferred generic", "001"]
        assert "34 per 34 days" in doses["251872"][2]
        assert doses["314200"][1] == "000"
        assert all(
            entry[0].startswith(("Tier 2", "Tier 3", "Tier 4"))
            for entry in doses.values()
        )


def test_fhcp_dose_rules_and_exchange_summaries():
    from scripts.national_fhcp import BASE, LISTS

    refs = json.loads((SITE / "rx/FL.json").read_bytes())
    ids = {pid: key for pid, key in refs.items() if pid.startswith("56503FL")}
    assert len(ids) == 25
    assert len(set(ids.values())) == len(LISTS)
    for key in set(ids.values()):
        data = json.loads((SITE / f"rx/{key}.json").read_bytes())
        source = data["sources"][0]
        name = source.removeprefix(BASE).removesuffix(".pdf")
        assert data["year"] == 2027 and len(data["rows"]) == LISTS[name][1]
        rules = {n: data["rules"][ref] for n, ref, _ in data["rows"]}
        assert all(
            "FHCP pharmacy required" in note
            for _, flags, note in rules.values()
            if "1" in flags[:2]
        )
        doses = {
            code: data["rules"][data["rows"][int(i)][1]]
            for i, items in data["strengths"].items()
            for _, code in items
            if code
        }
        tier = "Tier 2" if name == "Standard_Formulary" else "Tier 3"
        assert doses["251872"] == doses["314200"] == [tier, "000", "PDF page 81"]
        assert doses["197806"][0] == "Tier 2"


def test_prime_network_drug_rules():
    from scripts.national_dean import LISTS

    refs = json.loads((SITE / "rx/WI.json").read_bytes())
    for brand, (prefixes, count, url, _, totals) in LISTS.items():
        keys = [key for pid, key in refs.items() if pid.startswith(prefixes)]
        assert len(keys) == count and len(set(keys)) == 1
        data = json.loads((SITE / f"rx/{keys[0]}.json").read_bytes())
        assert data["sources"] == [url] and len(data["rows"]) == sum(totals)
        rules = {name: data["rules"][r] for name, r, _ in data["rows"]}
        tier, flags, note = rules["baclofen oral soln 10MG/5ML (BACLOFEN equiv)"]
        assert tier.startswith("Tier 3" if brand == "DeanCare" else "Tier 4")
        assert flags == "?00" and "age 9 years and older" in note
        assert rules["pantoprazole EC tab (PROTONIX equiv)"][2].startswith(
            "Strength unspecified"
        )
        assert (
            rules["pantoprazole sodium packet (PROTONIX PAK equiv)"][0] == "Not covered"
        )
        assert ["clopidogrel oral tablet 75 mg", "309362"] in [
            dose for doses in data["strengths"].values() for dose in doses
        ]


def test_idaho_qhp_drugs_and_reference_brands():
    from scripts.national_bci_rx import URL

    root = SITE / "rx/2027"
    refs = json.loads((root / "ID.json").read_bytes())
    plans = {
        p["id"]
        for file in (SITE / "data/ID27").glob("*.json")
        for p in json.loads(file.read_bytes())["plans"]
        if p["issuer"] == "Blue Cross of Idaho"
    }
    assert len(plans) == 64
    (key,) = {refs[pid] for pid in plans}
    data = json.loads((root / (key + ".json")).read_bytes())
    assert (
        len(data["rows"]) == 2761 and data["sources"] == [URL] and data["year"] == 2027
    )
    rules = {name: data["rules"][r] for name, r, _ in data["rows"]}
    assert rules["acetaminophen-codeine oral solution"][1] == "111"
    assert "Age limit" in rules["acetaminophen-codeine oral solution"][2]
    assert rules["pantoprazole sodium oral tablet delayed release"][2].startswith(
        "Strength unspecified"
    )
    assert "Protonix" not in rules
    assert "Reference brand" in rules["ibuprofen oral tablet 400 mg, 600 mg, 800 mg"][2]
    codes = {
        code for i, doses in data["strengths"].items() for _, code in doses if code
    }
    assert {"197805", "197806", "197807"} <= codes
    for i in data["strengths"]:
        assert data["rules"][data["rows"][int(i)][1]][0] in (
            "Preferred generic",
            "Non-preferred generic",
        )


def test_carefirst_exchange_rules():
    from scripts.national_carefirst_rx import MARKETS, URL

    root = SITE / "rx/2027"
    files = set()
    for state, (count, prefixes, _) in MARKETS.items():
        refs = json.loads((root / (state + ".json")).read_bytes())
        keys = [key for pid, key in refs.items() if pid.startswith(prefixes)]
        assert len(keys) == count
        files.update(keys)
    (key,) = files
    data = json.loads((root / (key + ".json")).read_bytes())
    assert data["sources"] == [URL] and data["year"] == 2027
    assert len(data["rows"]) == 4100
    rules = {name: (data["rules"][r], code) for name, r, code in data["rows"]}
    assert rules["pantoprazole sodium ec tab 20 mg (base equiv)"] == (
        ["Tier 1 · Generic", "000", "PDF page 126"],
        "251872",
    )
    assert rules["febuxostat tab 40 mg"][0][1] == "?10"
    assert rules["ketorolac tromethamine inj 15 mg/ml"][0][0] == "Medical benefit only"
    assert "Check eligibility" in rules["metformin hcl tab 850 mg"][0][0]
    assert "Check eligibility" in rules["glipizide tab 5 mg"][0][0]
    assert rules["alendronate sodium tab 10 mg"][0][0] == "Tier 1 · Generic"
    assert all(rule[0] == "Tier 1 · Generic" for rule, code in rules.values() if code)


def test_wellmark_dose_form_and_quantity_exception():
    from scripts.national_wellmark import MARKETS, PDF, schedule

    assert len(schedule(SITE)) == 45
    files = set()
    for state, (prefix, count) in MARKETS.items():
        refs = json.loads((SITE / f"rx/{state}.json").read_bytes())
        keys = [key for pid, key in refs.items() if pid.startswith(prefix)]
        assert len(keys) == count
        files.update(keys)
    (key,) = files
    data = json.loads((SITE / f"rx/{key}.json").read_bytes())
    assert data["sources"] == [PDF] and data["year"] == 2027
    assert len(data["rows"]) == 3941
    rules = {name: data["rules"][r] for name, r, _ in data["rows"]}
    assert rules["nitazoxanide 500 mg tab"][1:] == [
        "001",
        "QL (20 TAB PER 10 DAY(S)), Preapproval for extra quantity (QL varies) · PDF page 23",
    ]
    assert rules["pantoprazole sodium 40 mg packet"][1] == "101"
    assert rules["BYETTA 10 MCG PEN 10 MCG/0.04ML SOLN PEN exenatide"][1] == "101"
    assert any(
        flags == "?01" and "Preapproval varies" in note
        for _, flags, note in data["rules"]
    )
    doses = {
        code: (label, data["rules"][data["rows"][int(i)][1]])
        for i, opts in data["strengths"].items()
        for label, code in opts
        if code
    }
    assert doses["251872"] == (
        "pantoprazole sodium 20 mg tab dr",
        ["Tier 1", "000", "PDF page 165"],
    )
    assert doses["314200"][0] == "pantoprazole sodium 40 mg tab dr"
    assert all(rule[0] in {"Tier 1", "Tier 2", "Tier 3"} for _, rule in doses.values())


def test_minnesota_historical_medica_rules():
    from scripts.national_medica_mn import DOCS

    refs = json.loads((SITE / "rx/MN.json").read_bytes())
    assert len(refs) == 84 and all(pid.startswith("31616MN") for pid in refs)
    (key,) = set(refs.values())
    data = json.loads((SITE / f"rx/{key}.json").read_bytes())
    assert data["year"] == 2026 and len(data["rows"]) == 2330
    assert data["sources"][0].endswith("2026-IFB-Formulary-MN.pdf")
    rules = {name: data["rules"][r] for name, r, _ in data["rows"]}
    for name in [
        "permethrin topical cream 5 %",
        "levobunolol ophthalmic (eye) drops 0.5 %",
        "alfuzosin oral tablet extended release 24 hr 10 mg",
    ]:
        assert rules[name][:2] == ["Tier 2 · Preferred generic", "000"]
    tier, flags, note = rules["pantoprazole oral tablet,delayed release (dr/ec) 20 mg"]
    assert "Check eligibility" in tier and flags == "001" and "34 per 34 days" in note
    costs = json.loads((SITE / "standards/MN2026.json").read_bytes())["medica"]
    assert (
        len(costs) == 5 and costs.keys() == DOCS.keys() and costs.keys() <= refs.keys()
    )
    for pid, doc in costs.items():
        assert doc["url"] == DOCS[pid][0]
        assert len(doc["benefits"]) == 10


def test_upmc_advantage_choice():
    from scripts.national_upmc import FORMULARY
    from scripts.national_upmc_rx import rule

    root = SITE / "rx/2027"
    key = json.loads((root / "PA.json").read_bytes())["16481PA0050101"]
    data = json.loads((root / (key + ".json")).read_bytes())
    assert data["sources"] == [FORMULARY]
    entries = {n: data["rules"][i] for n, i, _ in data["rows"]}
    assert len(entries) == len(data["rows"]) == 2606
    assert entries["OZEMPIC SUBCUTANEOUS PEN INJECTOR"] == [
        "Preferred brand or generic (PBG)",
        "101",
        "Strength unspecified · PDF page 66",
    ]
    assert entries["aripiprazole oral tablet"][1] == "?01"
    assert "under age 12" in entries["aripiprazole oral tablet"][2]
    assert "Limited pharmacy availability" in entries["abiraterone oral tablet"][2]
    assert entries["itraconazole oral solution"][1] == "010"
    assert entries["cephalexin oral capsule 750 mg"][0] == "Nonpreferred (NP)"
    assert (
        entries["cephalexin oral capsule 250 mg, 500 mg"][0] == "Preferred generic (PG)"
    )
    _, flags, note = rule(
        35, "test", "PG", "PA < 12 years of age; ST > 12 years\nof age; QL"
    )
    assert flags == "??1" and "Step therapy over age 12" in note


def test_ibx_january_changes():
    from scripts.national_ibx_rx import SOURCE

    folder = SITE / "rx/2027"
    mapping = json.loads((folder / "PA.json").read_bytes())
    data = json.loads((folder / (mapping["31609PA0070002"] + ".json")).read_bytes())
    assert data["sources"] == [SOURCE]
    assert data["partial"] == "IBX Value · January 2027 changes only"
    entries = {n: data["rules"][i] for n, i, _ in data["rows"]}
    assert len(entries) == 254
    assert sum(t == "Not covered" for t, _, _ in entries.values()) == 77
    assert entries["allopurinol oral tablet 200 mg"] == [
        "Low-cost generic",
        "100",
        "PDF page 1",
    ]
    assert entries["allopurinol oral tablet 100 mg, 300 mg"][1] == "000"
    assert entries["Epclusa Tablet 200-50mg Oral"][:2] == ["Specialty", "101"]
    assert entries["Epclusa Tablet 400-100mg Oral"][0] == "Not covered"
    assert "exception" in entries["Epclusa Tablet 400-100mg Oral"][2]
    assert (
        entries["Stelara Solution 45mg/0.5ml Subcutaneous"][2]
        == "Excluded · PDF page 22"
    )
    assert not any("Hympavzi" in n or "Xanax" in n for n in entries)


def test_mountain_coop_local_networks_follow_county_and_year():
    for state, prefix, suffix in (("ID", "38128ID", "@27"), ("MT", "32225MT", "")):
        catalogs = json.loads((SITE / f"data/{state}.json").read_bytes())
        matched = {"index": set(), "facilities": set()}
        available = set()
        for county, (_, _, key) in catalogs.items():
            file = SITE / (
                "data/ID27/" + county + ".json"
                if suffix
                else "data/MT/" + key + ".json"
            )
            plans = json.loads(file.read_bytes())["plans"]
            ids = set()
            for p in plans:
                if not p["id"].startswith(prefix):
                    continue
                if suffix:
                    assert p["previousId"].startswith("ID27-") and not p["localId"]
                ids.add(p["id"] + suffix)
            available.update(ids)
            for category, found in matched.items():
                directory = SITE / "places" / county / (category + ".json")
                if not directory.exists():
                    continue
                groups = json.loads(directory.read_bytes())["matches"]
                local = {
                    pid
                    for g in groups
                    for pid in g
                    if pid.startswith(prefix) and (not suffix or pid.endswith(suffix))
                }
                assert local <= ids
                found.update(local)
        assert available and matched["index"] == matched["facilities"] == available


def test_coop_shared_parts_only(monkeypatch):
    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    import national_coop_rates as coop

    def entry(ids, parts):
        return {
            "reporting_plans": [
                {
                    "plan_market_type": "individual",
                    "plan_id_type": "hios",
                    "plan_id": pid,
                }
                for pid in ids
            ],
            "in_network_files": [
                {
                    "location": coop.PARTS
                    + f"2026/12/0/2026-12-01_mountain-health-co-op_{i}_in-network-rates.json.gz"
                }
                for i in parts
            ],
        }

    standard = [prefix + "000101" for prefix in coop.PRODUCTS]
    index = {
        "reporting_entity_name": "mountain-health-co-op",
        "reporting_structure": [
            entry(standard + ["32225MT015000806"], [1, 2]),
            entry(["32225MT009000104"], [2, 3]),
        ],
    }
    batches = list(coop.schedules(index))
    assert len(batches) == 4
    for _, _, _, ids, files in batches:
        assert len(ids) == 1
        if ids == {"32225MT0090001"}:
            assert len(files) == 1 and files[0].endswith("_2_in-network-rates.json.gz")
        else:
            assert len(files) == 2


def test_highmark_network_and_derived_samples(monkeypatch):
    import pytest

    monkeypatch.syspath_prepend(str(SITE.parent.parent / "scripts"))
    from national_benchmarks import aggregate
    from national_hmhs import NETWORKS, parts

    wv = next(n for n in NETWORKS if n.code == "WVPP")
    plan = {
        "issuer_name": "Highmark WV",
        "plan_id": "31274WV056",
        "plan_id_type": "hios",
        "plan_market_type": "individual",
        "plan_name": "DIRECT PAY:Highmark WV:443000000647",
    }
    url = wv.base + "2026-11-24_000000647_in-network-rates_01_of_01.json.gz"
    index = {
        "reporting_entity_name": wv.issuer,
        "last_updated_on": "2026-11-25",
        "reporting_structure": [
            {"reporting_plans": [plan], "in_network_files": [{"location": url}]}
        ],
    }
    assert parts(index, wv) == ([url], {"31274WV056"})
    plan["plan_name"] = "DIRECT PAY:Highmark WV:443000000649"
    with pytest.raises(ValueError, match="Missing PPO"):
        parts(index, wv)
    records = [
        (f"5400{i}", {"derived": True, "related": {"99213": [95, 5]}}) for i in range(6)
    ]
    assert aggregate(records, ["54"]) == {"54": {}}


def test_mvp_individual_market_drug_lists():
    from scripts.national_mvp_rx import BASE, LISTS

    folder = SITE / "rx/2027"
    for state, total, page, limit in (("VT", 8215, 246, 10), ("NY", 8185, 248, 20)):
        mapping = json.loads((folder / f"{state}.json").read_bytes())
        ids = {
            p["id"]
            for f in (SITE / "data" / (state + "27")).glob("*.json")
            for p in json.loads(f.read_bytes())["plans"]
            if p["issuer"] == "MVP Health Care"
        }
        assert len(ids) == LISTS[state][-1]
        (key,) = {mapping[pid] for pid in ids}
        assert {pid for pid, v in mapping.items() if v == key} == ids
        data = json.loads((folder / (key + ".json")).read_bytes())
        assert data["year"] == 2027 and data["sources"] == [
            BASE + LISTS[state][0] + "-small-group-individual-family-plan-formulary.pdf"
        ]
        assert len(data["rows"]) == total
        items = {name: (data["rules"][i], code) for name, i, code in data["rows"]}
        assert items["pantoprazole sodium ec tab 20 mg (base equiv)"] == (
            ["Tier 1", "001", f"QL (60 tabs every 30 days) · PDF page {page}"],
            "251872",
        )
        assert items["OZEMPIC INJ 2MG/3ML"][0][:2] == ["Tier 2 · Check benefit", "100"]
        entry = items["fentanyl td patch 72hr 12 mcg/hr"][0]
        assert entry[1] == "011" and f"{limit} patches every 30 days" in entry[2]


def test_marketplace_level_gates():
    from scripts.national_levels import SOURCE, level

    baseline = json.loads(SOURCE.read_bytes())
    enrollment = baseline["selections"]
    assert len(enrollment) == 51 and sum(enrollment.values()) == 23130860
    assert sorted(enrollment, key=enrollment.get, reverse=True)[:15] == [
        "FL",
        "TX",
        "CA",
        "GA",
        "NC",
        "SC",
        "TN",
        "NJ",
        "PA",
        "MI",
        "OH",
        "AL",
        "IL",
        "MA",
        "UT",
    ]
    assert level(False, 100, 100, 2, 2, 1) == 0
    assert level(True, 89, 100, 2, 2, 1) == 1
    assert level(True, 90, 100, 0, 2, 1) == 2
    assert level(True, 90, 100, 2, 0, 1) == 2
    assert level(True, 90, 100, 2, 2, 0.5) == 3
    assert level(True, 90, 100, 2, 2, 0.51) == 4


def test_california_anthem_and_sharp():
    from scripts.national_ca_individual import LISTS

    folder = SITE / "rx/2027"
    mapping = json.loads((folder / "CA.json").read_bytes())
    for prefix, (url, _, _, count, _, _, total) in LISTS.items():
        keys = [key for pid, key in mapping.items() if pid.startswith(prefix)]
        assert len(keys) == count and len(set(keys)) == 1
        data = json.loads((folder / (keys[0] + ".json")).read_bytes())
        assert data["sources"] == [url] and data["year"] == 2027
        assert len(data["rows"]) == total
        ozempic = [
            data["rules"][i]
            for name, i, _ in data["rows"]
            if name.startswith("OZEMPIC")
        ]
        if prefix == "92499CA":
            assert data["partial"] == "Sharp 2027 draft"
            assert len(ozempic) == 2 and all(
                rule[1] == "?11" and "Preapproval if step not met" in rule[2]
                for rule in ozempic
            )
        else:
            assert len(ozempic) == 3 and all(rule[1] == "101" for rule in ozempic)
            assert len(data["strengths"]) == 145


def test_regence_idaho_requires_common_rules(tmp_path):
    import pytest

    from scripts.national_rx import CAMBIA, extract, regence_common_list

    rows = [
        {
            "drug_name": "Example",
            "plans": [
                {"plan_id": "44648ID1290027", "years": [2026]},
                {"plan_id": "44648ID1290028", "years": [2027]},
                {"plan_id": "00000ID1290028", "years": [2027]},
            ],
        }
    ]
    path = tmp_path / "drugs.json"
    path.write_text(json.dumps(rows))
    assert set(extract(path, {}, regence_idaho=True)) == {"44648ID1290028"}
    assert not extract(path, {})
    local = {f"ID27-{i}" for i in range(11)}
    data = {f"44648ID{i:07}": set(range(6000)) for i in range(11)}
    links = dict.fromkeys(data, CAMBIA)
    bad = "44648ID0000001"
    with pytest.raises(ValueError, match="diverging"):
        regence_common_list({**data, bad: set(range(1, 6001))}, links, local)
    with pytest.raises(ValueError, match="diverging"):
        regence_common_list(data, {**links, bad: set()}, local)
    assert regence_common_list(data, links, local) == set(range(6000))


def test_new_york_reference_refresh(monkeypatch, tmp_path):
    import pytest

    from scripts import national_premiums

    expected = json.loads((SITE / "premiums/NY2027.json").read_bytes())
    areas = {
        fips: {"example": tuple(row["rates"][0])}
        for fips, row in expected["counties"].items()
    }
    monkeypatch.setattr(national_premiums, "prices", lambda *_: {"NY": areas})
    assert national_premiums.new_york(tmp_path) == expected
    areas["36005"]["example"] = (1, 12)
    with pytest.raises(ValueError, match="36005"):
        national_premiums.new_york(tmp_path)
    del areas["36005"]
    with pytest.raises(ValueError, match="Incomplete New York"):
        national_premiums.new_york(tmp_path)
