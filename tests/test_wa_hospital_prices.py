import csv
import zipfile
from pathlib import Path

import pytest


@pytest.mark.parametrize("compressed", [True, False])
def test_wa_cash_disclosures_match_only_unmodified_outpatient_facility_codes(
    tmp_path, compressed, monkeypatch
):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1]))
    from scripts.wa_hospital_prices import peacehealth

    path = tmp_path / "charges.csv"
    with path.open("w") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "hospital_name",
                "last_updated_on",
                "version",
                "location_name",
                "hospital_address",
                "license_number|WA",
            ]
        )
        writer.writerow(
            ["Sample", "3/20/2026", "3.0.0", "Sample", "WA address", "00001"]
        )
        writer.writerow(
            [
                "description",
                "code|1",
                "code|1|type",
                "code|2",
                "code|2|type",
                "code|3",
                "code|3|type",
                "modifiers",
                "setting",
                "drug_unit_of_measurement",
                "drug_type_of_measurement",
                "standard_charge|gross",
                "standard_charge|discounted_cash",
                "billing_class",
            ]
        )
        example = [
            "test",
            "73721",
            "CPT",
            "610",
            "RC",
            "",
            "",
            "",
            "outpatient",
            "",
            "",
            "600",
            "123.45",
            "facility",
        ]
        writer.writerow(example)
        writer.writerow(example)
        for index, value in [
            (1, "19330"),
            (4, "HCPCS"),
            (7, "RT"),
            (8, "inpatient"),
            (13, "professional"),
        ]:
            row = example.copy()
            row[index] = value
            row[12] = "250"
            writer.writerow(row)
    if compressed:
        target = tmp_path / "charges.zip"
        with zipfile.ZipFile(target, "w") as archive:
            archive.write(path, path.name)
        path = target
    site = {"key": "sample", "addresses": "WA address", "license": "00001"}
    result = peacehealth(path, site, {"73721"})
    assert result["updated"] == "2026-03-20"
    assert result["rows"]["73721"] == [
        {
            "kind": "cash",
            "setting": "outpatient",
            "payer": "",
            "label": "",
            "notes": "",
            "cents": [12345],
        }
    ]
    with pytest.raises(ValueError, match="license"):
        peacehealth(path, {**site, "license": "00002"}, {"73721"})
