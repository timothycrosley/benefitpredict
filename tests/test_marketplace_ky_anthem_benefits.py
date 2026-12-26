import copy

import pytest

from scripts import marketplace_anthem_sbc as shared
from scripts import marketplace_ky_anthem_benefits as ky
from tests.test_marketplace_il_areas import ledger


def test_wrong_exchange_year_network_or_language():
    row = {
        "state": "KY",
        "contractCode": "1234",
        "excngPlnId": "On",
        "marketUnit": "Individual",
        "language": "English",
        "docType": "SBC",
        "planName": "Example",
        "planType": "HMO",
        "coveragePeriod": "01/01/2027 - 12/31/2027",
        "networkID": "Pathway HMO",
        "planStatus": "New/Renew",
    }
    assert ky.match(row, "1234", "Example")
    for key, value in [
        ("state", "VA"),
        ("excngPlnId", "Off"),
        ("coveragePeriod", "01/01/2026 - 12/31/2026"),
        ("networkID", "Pathway Transition HMO"),
        ("language", "Spanish"),
        ("planName", "Example CSR"),
    ]:
        assert not ky.match(row | {key: value}, "1234", "Example")


def test_office_and_limits():
    assert shared.limits(
        "$3,500/person or $7,000/family for In-Network Providers."
    ) == [
        350000,
        700000,
    ]
    with pytest.raises(ValueError):
        shared.limits("$3,500/person or $7,000/family for Out-of-Network Providers.")
    shared.check_office("$40/visit, deductible does not apply", "40", "Not Applicable")
    with pytest.raises(ValueError):
        shared.check_office(
            "$45/visit, deductible does not apply", "40", "Not Applicable"
        )
    with pytest.raises(ValueError):
        shared.check_office(
            "30% coinsurance", "Not Applicable", "35 Coinsurance after deductible"
        )


def test_replay_keeps_rates_separate():
    db = ledger()
    db.execute("create table official_resource(plan,kind,label,url,status)")
    pid = "36239KY1210001"
    records = {
        pid: {
            "counties": ["21001"],
            "name": "Name",
            "contract": "1234",
            "source": "https://example.org",
        }
    }
    db.execute(
        "insert into official_supply(state,plan,county,name,standard_benefits,premium_ready) values('KY',?,'21001','Name',0,0)",
        (pid,),
    )
    for _ in range(2):
        ky.merge(db, records)
    assert db.execute(
        "select standard_benefits,premium_ready from official_supply"
    ).fetchall() == [(1, 0)]
    assert db.execute("select count(*) from official_resource").fetchone() == (1,)
    changed = copy.deepcopy(records)
    changed[pid]["counties"].append("21003")
    with pytest.raises(ValueError):
        ky.merge(db, changed)
