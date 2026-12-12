"""The same billing group can have different rates in different counties."""
import datetime
import json
import sys
from pathlib import Path

import duckdb
import httpx
import pytest

from benefitpredict.regions.wa.county_rates import CountyBook, WA
from benefitpredict.regions.wa.king.prices import PriceBook

sys.path.insert(0, str(Path(__file__).parents[1]))
try:
    from scripts.wa_kaiser_nw import KP_PRICING_BASE, discover
finally:
    sys.path.pop(0)


def test_split_billing_groups_by_wa_practice_city_and_zip(monkeypatch):
    book = object.__new__(CountyBook)
    # Isolate the geographic part from the nationwide group-volume filter.
    monkeypatch.setattr(PriceBook, "_drop_distant_groups", lambda self: None)
    with duckdb.connect() as con:
        book.con = con
        con.execute("CREATE TABLE reg(npi VARCHAR, zip VARCHAR, city VARCHAR, state VARCHAR)")
        con.execute("""INSERT INTO reg VALUES
            ('1','98944','Sunnyside','WA'), ('2','98671','WASHOUGAL','WA'),
            ('3','98944','SUNNYSIDE','OR'), ('4','00000','UNKNOWN','WA'),
            ('5','98331','FORKS','WA')""")
        con.execute("CREATE TABLE g AS SELECT npi, '123' org FROM reg")
        book._drop_distant_groups()
        assert con.execute("SELECT npi, org FROM g ORDER BY npi").fetchall() == [
            ("1","Yakima|123"), ("2","Clark|123"), ("5","Clallam|123")
        ]


def test_shared_zips_are_consistent():
    shared = json.loads((WA / "data/shared-zips.json").read_text())
    for z, cities in json.loads((WA / "data/zip-cities.json").read_text()).items():
        assert set(cities.values()) <= set(shared[z])


def test_northwest_requires_individual_wa_plan_and_one_published_source():
    path = "/nw/network.zip"
    plan = dict(plan_market_type="individual", plan_id="23371WA1780003")
    files = [{"location": KP_PRICING_BASE + path}]
    def respond(request):
        if request.url.path.endswith("_List.txt"):
            return httpx.Response(200, text="/nw/2026-12-01_KFHP-NW_index.json 100\n" + path + " 400")
        return httpx.Response(200, json={"reporting_structure": [
            {"reporting_plans": [plan], "in_network_files": files}
        ]})
    month = datetime.date(2026,12,12)
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        assert discover(client, month) == (files[0]["location"], {plan["plan_id"]})
        plan["plan_market_type"] = "group"
        with pytest.raises(ValueError):
            discover(client, month)
        plan["plan_market_type"] = "individual"
        files.append({"location": KP_PRICING_BASE + "/nw/another.zip"})
        with pytest.raises(ValueError):
            discover(client, month)
