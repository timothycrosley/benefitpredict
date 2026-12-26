import hashlib
import json
import sqlite3

import pytest

from scripts import marketplace_id_selecthealth as audit


@pytest.fixture
def issuer(tmp_path, monkeypatch):
    db = sqlite3.connect(":memory:")
    db.executescript("""
        create table directory_file(url,legacy_check,path,declared_sha,retrieved_at);
        create table filing(plan,state,name,submission);
        create table current_basket(state,issuer,plan,name,county);
        insert into current_basket values ('ID','26002','26002ID0010005','SLHN','16001');
        insert into filing values ('26002ID0010005','ID','SLHN Silver','URR-26002ID-2027-10');
    """)
    row = {
        "plan_id_type": "HIOS-PLAN-ID",
        "plan_id": "26002ID0010005",
        "years": [2027],
        "summary_url": "https://example.org/?state=ut&id=OTHER",
        "network": [{"network_tier": "PREFERRED"}],
        "marketing_name": "SLHN Silver",
        "last_updated_on": "2026-12-09",
    }
    source = tmp_path / "issuer.json"
    raw = json.dumps(
        [
            row,
            dict(row, marketing_name="Old title"),
            dict(row, years=[2026], marketing_name="Previous"),
        ]
    ).encode()
    source.write_bytes(raw)
    db.execute(
        "insert into directory_file values (?, 'ok', ?, ?, null)",
        (audit.SOURCE, str(source), hashlib.sha256(raw).hexdigest()),
    )

    def mock_docs(key, name, cache, manifest):
        return {"code": manifest[key][0]}

    monkeypatch.setattr(audit, "documents", mock_docs)
    yield db
    db.close()


def test_issuer_titles_do_not_override_variant_links(issuer, tmp_path):
    result = audit.audit(issuer, tmp_path)
    assert result["variant_count"] == 4
    item = result["plans"]["26002ID0010005"]
    assert item["other_titles_held"] == ["Old title"]
    assert not item["base_code_in_links"]
    assert item["variant_documents"]["26002ID0010005-01"]["code"] == "I70C1438"


@pytest.mark.parametrize(
    "sql",
    [
        "update filing set name='Wrong'",
        "delete from filing",
        "update directory_file set declared_sha='changed'",
        "update current_basket set name='SAHA'",
        "insert into filing select plan,state,name,'URR-26002ID-2027-11' from filing",
    ],
)
def test_identity_guards(issuer, tmp_path, sql):
    issuer.execute(sql)
    with pytest.raises(ValueError):
        audit.audit(issuer, tmp_path)


@pytest.mark.parametrize("date,av", [("2027", "73%"), ("2026", "73%"), ("2027", "94%")])
def test_coverage_headers(monkeypatch, tmp_path, date, av):
    key = "26002ID0010005-04"
    code = "I70C1441"
    digest = hashlib.sha256(b"mock").hexdigest()
    for kind in ("sbc", "mps"):
        (tmp_path / (code + kind + ".pdf")).write_bytes(b"mock")
    responses = iter(
        [
            f"INDIVIDUAL PAYMENT SUMMARY ID 01/01/2027 {code}\nSLHN Silver - 73% AV",
            f"Coverage Period: 01/01/{date} - 12/31/{date}\nPOS\nSLHN Silver - {av} AV",
        ]
    )
    monkeypatch.setattr(
        audit.subprocess, "check_output", lambda *a, **kw: next(responses).encode()
    )
    args = (key, "SLHN Silver", tmp_path, {key: (code, digest, digest)})
    if (date, av) == ("2027", "73%"):
        assert audit.documents(*args)["sbc"]["sha256"] == digest
    else:
        with pytest.raises(ValueError):
            audit.documents(*args)
