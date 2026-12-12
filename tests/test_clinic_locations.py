from benefitpredict.regions.wa.king.build import clinic_locations


def test_clinic_points_use_city_for_rural_zip_and_missing_zip_only():
    zips = {"98022": [47.1695, -121.6846], "98101": [47.6109, -122.3364]}
    clinics = [
        {"z": {"98022": "Enumclaw"}},
        {"z": {"98101": "Seattle", "98124": "Seattle"}},
        {"z": {"98113": "Seattle"}},
        {"ships": 1},
    ]
    assert clinic_locations(clinics, zips) == {
        "98022": [47.2022, -121.989],
        "98113": [47.6193, -122.3515],
    }
    assert zips["98022"] == [47.1695, -121.6846]


def test_no_city_point_for_conflicting_or_unreviewed_towns():
    clinics = [
        {"z": {"98022": "Enumclaw"}},
        {"z": {"98022": "Other"}},
        {"z": {"99999": "Unknown"}},
    ]
    assert clinic_locations(clinics, {"98022": [47.1695, -121.6846]}) == {}
