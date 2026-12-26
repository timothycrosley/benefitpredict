import pytest

from scripts.marketplace_newmexico_bcbs import contract
from scripts.marketplace_newmexico_osi import CARRIERS, benchmarks, geography, identity


def test_contract_requires_cover_title_residency_and_statewide_service():
    title = "Design - On Exchange"
    body = (
        title
        + "\fNM478564.0127_I_H_OE You must reside, or live or work in the geographic Service Area designated by the Plan.\fService Area — The geographic area where BCBSNM is authorized to provide services as a Health Maintenance Organization, which is state-wide and includes all counties in New Mexico."
    )
    assert contract(body, title) == (3, 2)
    for wrong in ("On Exchange", "all counties", "reside", "0127"):
        with pytest.raises(ValueError):
            contract(body.replace(wrong, "changed"), title)


def column():
    p = {
        "issuer": "75605",
        "metal": "Bronze",
        "serff": "test",
        "name": "Bronze - Off Exchange",
        "hios_id": "75605NM0390079",
    }
    r = (
        [
            {"C": v}
            for v in [
                CARRIERS["75605"],
                "test",
                "Expanded Bronze",
                "HMO",
                p["name"],
                p["hios_id"],
                "On-Exchange",
                "Non-Tobacco",
            ]
        ]
        + [{} for _ in range(51)]
        + [{"C": "Tobacco"}]
    )
    return p, r


@pytest.mark.parametrize("row", [0, 1, 2, 3, 4, 5, 6, 7, 59])
def test_identity_requires_explicit_exchange_status_and_all_fields(row):
    p, r = column()
    identity(r, "C", p)
    r[row]["C"] = "Off-Exchange"
    with pytest.raises(ValueError):
        identity(r, "C", p)


def test_partial_zip_or_region_drift_not_accepted():
    data = {i: [f"County{i} County", "2"] for i in range(33)}
    html = "".join(
        f"<tr><td><p>Rating Area 2</p></td><td><p>County{i}</p></td><td><p>&nbsp;</p></td></tr>"
        for i in data
    )
    geography(html, data)
    for wrong in (
        html.replace("&nbsp;", "900", 1),
        html.replace("Rating Area 2", "Rating Area 3", 1),
    ):
        with pytest.raises(ValueError):
            geography(wrong, data)


def test_all_benchmark_ids_and_amounts_required():
    records = [
        {
            "area": area,
            "plan_id": str(i),
            "metal": "Silver",
            "rates": [i * 100] * 51,
            "carrier": "Test",
        }
        for area in "12345"
        for i in [1, 2, 3]
    ]
    sheet = (
        [{"B": "Plan Year 2027"}, {}]
        + [
            {"B": "Rating Area " + area, "C": age, "D": "2.00", "E": "2", "F": "Test"}
            for area in "12345"
            for age in ("21", "40", "55")
        ]
        + [{"B": "Note: based on On-Exchange plans only."}]
    )
    benchmarks(sheet, records)
    for k, v in [("D", "2.01"), ("E", "1"), ("F", "Other")]:
        copy = [row.copy() for row in sheet]
        copy[2][k] = v
        with pytest.raises(ValueError):
            benchmarks(copy, records)
