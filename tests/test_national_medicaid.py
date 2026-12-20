import pytest

from scripts import national_medicaid as medicaid


def test_medicaid_catalog():
    data = medicaid.catalog()
    medicaid.validate(data)
    assert len(data) == 50 and "DC" in data and "WA" not in data


@pytest.mark.parametrize("error", ["state", "area", "benefit", "source", "approval", "materials", "date"])
def test_incomplete_review_rejected(error):
    data = medicaid.catalog()
    if error == "state":
        del data["DC"]
    if error == "area":
        data["AZ"]["plans"][0]["counties"] = ["24001"]
    if error == "benefit":
        data["MD"]["plans"][0]["details"].clear()
    if error == "source":
        data["MS"]["url"] = "http://example.org/"
    if error == "approval":
        data["MS"]["plans"][0]["authorization"]["url"] = ""
    if error == "materials":
        del data["VA"]["plans"][0]["materials"]
    if error == "date":
        data["TN"]["plans"][0]["materials"]["checked"] = "2029-03-01"
    with pytest.raises(ValueError):
        medicaid.validate(data)


def test_monthly_review(monkeypatch):
    data = medicaid.catalog()
    monkeypatch.setattr(medicaid, "download", lambda url: b"abc")
    previous = medicaid.review(data, {})
    assert previous["MS"]["status"] == "new"
    previous["MS"]["sha256"] = "different"
    previous["RI"]["url"] += "/old"
    report = medicaid.review(data, previous)
    assert report["MS"]["status"] == report["RI"]["status"] == "changed"
    assert report["AK"]["status"] == "unchanged"

    def unavailable(url):
        raise TimeoutError("no response")

    monkeypatch.setattr(medicaid, "download", unavailable)
    failed = medicaid.review(data, previous)
    assert failed["MS"]["status"] == "unavailable"
    failed = medicaid.review(data, failed)
    monkeypatch.setattr(medicaid, "download", lambda url: b"abc")
    recovered = medicaid.review(data, failed)
    assert recovered["MS"]["status"] == "changed"
    assert recovered["AK"]["status"] == "unchanged"
    assert recovered["RI"]["status"] == "new"


def test_monthly_inventory_includes_all_sources(monkeypatch):
    data = medicaid.catalog()
    inventory = medicaid.documents(data)
    assert set(data) < set(inventory)
    assert any(key.startswith("WA-") for key in inventory)
    for state, doc in data.items():
        for plan in doc.get("plans", []):
            assert inventory[f"{state}-materials-{plan['name']}"] == plan["materials"]
            if "providerDirectory" in plan:
                assert inventory[f"{state}-providerDirectory-{plan['name']}"] == plan["providerDirectory"]
        for key in medicaid.SUPPLEMENTS:
            if key in doc:
                assert inventory[f"{state}-{key}"] == doc[key]
        for entry in [doc, *doc.get("plans", [])]:
            for source in medicaid.authorization_sources(entry):
                assert source["url"] in [s["url"] for s in inventory.values()]
    monkeypatch.setattr(medicaid, "download", lambda url: b"abc")
    older = medicaid.review(inventory, {})
    del inventory["CA-guide"]
    report = medicaid.review(inventory, older)
    assert report["CA-guide"]["status"] == "removed"
    assert "CA-guide" not in medicaid.review(inventory, report)


def test_shared_document_fetched_once_per_review(monkeypatch):
    requests = []

    def fetch(url):
        requests.append(url)
        return b"abc"

    monkeypatch.setattr(medicaid, "download", fetch)
    shared = {"url": "https://example.org/shared"}
    result = medicaid.review({"one": shared, "two": shared}, {})
    assert requests == [shared["url"]]
    assert result["one"] == result["two"]


def test_coverage_report_does_not_treat_unknowns_as_no_approval():
    by_state = {row["state"]: row for row in medicaid.coverage(medicaid.catalog())}
    assert "Hearing aids" in by_state["ME"]["program_rules"]
    assert by_state["ME"]["plan_count"] == 0
    assert by_state["MS"]["missing_by_service"]["Diagnostic CT, MRI or PET"] == [
        "Magnolia Health", "Molina Healthcare"
    ]
    assert by_state["AZ"]["county_filter"]
    review = by_state["MS"]["apple_health_topic_review"]
    assert len(review) == len(medicaid.APPLE_HEALTH_TOPICS)
    assert review["MRI, CT and PET scans"]["related_topics"] == ["Diagnostic CT, MRI or PET"]
    assert len(review["Spine surgery"]["without_related_guidance"]) == 3
    assert by_state["AL"]["apple_health_topic_review"]["MRI, CT and PET scans"]["related_topics"]


def test_county_gap_rejected():
    data = medicaid.catalog()
    for plan in data["AZ"]["plans"]:
        plan["except"] = ["04019"]
    with pytest.raises(ValueError, match="Missing counties"):
        medicaid.validate(data)


@pytest.mark.parametrize("error", ["overlap", "missing", "plan", "chart", "phone", "mixed"])
def test_regional_roster_rejected(error):
    data = medicaid.catalog()
    tx = data["TX"]
    first, second = tx["regions"][:2]
    if error == "overlap":
        second["counties"].append(first["counties"][0])
    if error == "missing":
        first["counties"].pop()
    if error == "plan":
        first["plans"].append("Unknown plan")
    if error == "chart":
        first["chart"]["title"] = ""
    if error == "phone":
        first["phones"] = {"Driscoll": "855-425-3247"}
    if error == "mixed":
        tx["plans"][0]["except"] = [first["counties"][0]]
    with pytest.raises(ValueError):
        medicaid.validate(data)


def test_regional_charts_are_monitored():
    data = medicaid.catalog()
    inventory = medicaid.documents(data)
    for region in data["TX"]["regions"]:
        assert inventory[f"TX-chart-{region['name']}"] == region["chart"]
    report = {r["state"]: r for r in medicaid.coverage(data)}
    assert report["TX"]["county_filter"]
    assert report["TX"]["regions"]["Nueces"]["counties"] == 14
    assert report["MA"]["town_count"] == 519


def test_unknown_town_service_area_rejected():
    data = medicaid.catalog()
    data["MA"]["plans"][0]["serviceAreas"].append("No such district")
    with pytest.raises(ValueError, match="Unknown town service area"):
        medicaid.validate(data)


def test_supplementary_evidence():
    data = medicaid.catalog()
    plan = data["ND"]["plans"][0]
    extra = plan["additionalAuthorization"][0]
    assert extra in medicaid.documents(data).values()
    assert set(medicaid.service_rules(plan)) == {"Emergency care", "Prescriptions"}
    extra["services"].update(plan["authorization"]["services"])
    with pytest.raises(ValueError, match="Duplicate authorization topic"):
        medicaid.validate(data)


def test_document_check_rejects_html_for_pdf_downloads(monkeypatch):
    import io
    from email.message import Message

    url = "https://example.org/PDF/member-handbook.ashx"
    response = io.BytesIO(b"<html>Error Page</html>")
    response.status = 200
    response.url = url
    response.headers = Message()
    response.headers["Content-Type"] = "text/html"
    monkeypatch.setattr(medicaid.urllib.request, "urlopen", lambda *a, **kw: response)
    with pytest.raises(ValueError, match="Expected PDF"):
        medicaid.download(url)


def test_provider_resources_tracked_by_scope():
    rows = {row["state"]: row for row in medicaid.coverage(medicaid.catalog())}
    assert all(r["provider_search"] or r["plan_directories"] for r in rows.values())
    assert rows["AZ"]["plan_directories"] == ["Arizona Complete Health"]
    assert not rows["AZ"]["provider_search"]
    assert rows["CT"]["provider_search"]


def test_review_summary_groups_shared_sources_and_skips_stable_links():
    failed = {"url": "https://example.org/guide", "status": "unavailable", "error": "timeout"}
    report = {"WA-book": {"url": "https://example.org/stable", "status": "unchanged"},
              "PA-A": failed, "PA-B": failed,
              "ME-old": {"url": "https://example.org/old", "status": "removed"}}
    result = medicaid.review_summary(report, medicaid.coverage(medicaid.catalog()))
    assert result.count(failed["url"]) == 1
    assert "PA-A, PA-B · timeout" in result
    assert "| ME | 0 | 0 | 0 | 0 | 0 | 1 |" in result
    assert "WA-book" not in result and "| WA |" in result


@pytest.mark.parametrize("state", ["AK", "PA"])
def test_missing_service_guidance_rejected(state):
    data = medicaid.catalog()
    doc = data[state]
    entry = doc.get("plans", [doc])[0]
    del entry["authorization"]
    entry.pop("additionalAuthorization", None)
    with pytest.raises(ValueError, match="Missing authorization guidance"):
        medicaid.validate(data)


def test_plan_extras_have_separate_sources_and_review_gaps():
    data = medicaid.catalog()
    inventory = medicaid.documents(data)
    for state, doc in data.items():
        for plan in doc.get("plans", []):
            for index, source in enumerate(plan.get("extraBenefits", [])):
                key = f"{state}-benefits-{plan['name']}-{index}"
                assert inventory[key] == source
                if "also" in source:
                    assert inventory[f"{key}-also"] == source["also"]
    rows = {row["state"]: row for row in medicaid.coverage(data)}
    gaps = rows["IA"]["missing_by_extra_benefit"]
    assert gaps["Meal delivery"] == []
    assert gaps["Asthma support"] == ["Iowa Total Care", "Molina Healthcare of Iowa"]


@pytest.mark.parametrize("error", ["duplicate", "empty", "missing", "future"])
def test_extra_benefit_evidence_validation(error):
    data = medicaid.catalog()
    sources = data["IA"]["plans"][0]["extraBenefits"]
    if error == "duplicate":
        sources.append(sources[0])
    if error == "empty":
        sources[0]["topics"].clear()
    if error == "missing":
        sources[0]["url"] = ""
    if error == "future":
        sources[0]["checked"] = "2030-01-01"
    with pytest.raises(ValueError):
        medicaid.validate(data)


@pytest.mark.parametrize("error", ["missing", "overlap", "wrong_county", "unknown_topic"])
def test_county_comparison_coverage(error):
    data = medicaid.catalog()
    rows = data["CA"]["plans"][2]["countyDetails"]
    if error == "missing":
        rows[0]["counties"].pop()
    if error == "overlap":
        rows[0]["counties"].append(rows[1]["counties"][0])
    if error == "wrong_county":
        rows[0]["counties"][0] = "06037"
    if error == "unknown_topic":
        rows[0]["topic"] = "Unknown"
    with pytest.raises(ValueError, match="county comparison"):
        medicaid.validate(data)


def test_monthly_report_tracks_missing_plan_comparisons():
    data = medicaid.catalog()
    assert not any(row["plans_without_benefit_comparison"] for row in medicaid.coverage(data))
    plan = data["IA"]["plans"][0]
    del plan["extraBenefits"]
    row = next(row for row in medicaid.coverage(data) if row["state"] == "IA")
    assert row["plans_without_benefit_comparison"] == [plan["name"]]


def test_retired_edition_and_current_resource_both_monitored():
    data = medicaid.catalog()
    auth = data["KY"]["plans"][2]["authorization"]
    inventory = medicaid.documents(data)
    assert inventory["KY-Passport"] == auth
    assert inventory["KY-Passport-current"] == auth["current"]
    auth["current"]["url"] = ""
    with pytest.raises(ValueError, match="Invalid document"):
        medicaid.validate(data)


def test_member_contacts_monitored_and_required_in_each_region():
    data = medicaid.catalog()
    plan = data["CA"]["plans"][0]
    inventory = medicaid.documents(data)
    assert inventory[f"CA-phoneSource-{plan['name']}"] == plan["phoneSource"]
    del plan["phone"]
    with pytest.raises(ValueError, match="Missing contact for CA"):
        medicaid.validate(data)
    data = medicaid.catalog()
    region = next(r for r in data["TX"]["regions"] if "Driscoll" in r["plans"])
    del region["phones"]["Driscoll"]
    with pytest.raises(ValueError, match="Missing contact for TX"):
        medicaid.validate(data)


def test_monthly_archive_and_recovery(tmp_path, monkeypatch):
    import hashlib
    import json
    from contextlib import nullcontext

    storage = medicaid.wa_storage
    monkeypatch.setattr(storage, "ROOT", tmp_path)
    monkeypatch.setattr(storage, "reservation", lambda *sizes: nullcontext(tmp_path))
    docs = {"AZ": {"url": "https://example.org/a"}, "TX": {"url": "https://example.org/b"}}
    monkeypatch.setattr(medicaid, "documents", lambda data: docs)
    monkeypatch.setattr(medicaid, "download", lambda url: b"original")
    legacy = tmp_path / "cache/medicaid/review-final.json"
    legacy.parent.mkdir(parents=True)
    legacy.write_text(json.dumps({"AZ": {**docs["AZ"], "sha256": "older"}}))
    first = medicaid.monthly({}, [])
    latest = tmp_path / "reports/medicaid/latest"
    assert latest.resolve() == first
    report = json.loads((first / "medicaid.json").read_text())
    assert report["AZ"]["status"] == "changed"
    assert report["TX"]["status"] == "new"
    archive = tmp_path / "raw/medicaid"
    original = archive / hashlib.sha256(b"original").hexdigest()
    assert list(archive.iterdir()) == [original]
    assert original.read_bytes() == b"original"

    def partial(url):
        if url.endswith("/b"):
            raise TimeoutError()
        return b"replacement"

    monkeypatch.setattr(medicaid, "download", partial)
    second = medicaid.monthly({}, [])
    assert latest.resolve() == second != first
    assert original.read_bytes() == b"original"
    changed = json.loads((latest / "medicaid.json").read_text())
    assert changed["TX"]["last_successful_sha256"] == original.name
    assert changed["AZ"]["status"] == "changed"
    assert (archive / changed["AZ"]["sha256"]).read_bytes() == b"replacement"

    def unavailable(*args):
        raise OSError("unavailable")

    monkeypatch.setattr(medicaid, "download", unavailable)
    with pytest.raises(RuntimeError, match="No Medicaid documents"):
        medicaid.monthly({}, [])
    monkeypatch.setattr(medicaid, "download", lambda url: b"new")
    monkeypatch.setattr(medicaid, "archive_document", unavailable)
    with pytest.raises(OSError):
        medicaid.monthly({}, [])
    assert latest.resolve() == second


def test_download_guard_rejects_wrong_mount_and_symlinks(tmp_path, monkeypatch):
    import subprocess

    storage = medicaid.wa_storage
    root = tmp_path / "ssd"
    root.mkdir()
    monkeypatch.setattr(storage, "ROOT", root)
    monkeypatch.setattr(storage, "CHECK", "false")
    monkeypatch.setattr(medicaid, "documents", lambda data: {})
    with pytest.raises(subprocess.CalledProcessError):
        medicaid.monthly({}, [])
    assert not list(root.iterdir())
    (root / "raw").symlink_to(tmp_path)
    for path in (tmp_path / "outside", root / "raw/medicaid", root / "../outside"):
        with pytest.raises(RuntimeError):
            storage.data_directory(path)
    with pytest.raises(OSError):
        storage.remaining(storage.RESERVE, medicaid.MAX_DOCUMENT)
