"""Validate every national catalog, including counties sharing the same listings."""

import json
import re

from scripts.national import SITE, STATES, SBE, service_areas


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
                assert p["rating"] in (None, 1, 2, 3, 4, 5)
                assert p["rates"] or p["id"].startswith("93689CA")
                for prices in p["rates"].values():
                    assert len(prices) in (1, 47) and min(prices) > 0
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
    row = dict(
        issuerid="1",
        serviceareaid="A",
        coverentirestate="false",
        county="Los Angeles - 06037",
        partialcounty="true",
        zipcode="90001, 90002",
    )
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
