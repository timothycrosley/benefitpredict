import re
from pathlib import Path

import httpx
import pytest

from benefitpredict._inpatient import INPATIENT
from scripts.marketplace_admissions import admission_key
from scripts.marketplace_discovery import category, clean, open_db
from scripts.marketplace_pages import PAGES, Links, page
from scripts.marketplace_workers import rank


@pytest.mark.parametrize(
    ("status", "text", "reason"),
    [
        (None, "Name or service not known", "DNS failure"),
        (None, "CERTIFICATE_VERIFY_FAILED", "TLS failure"),
        (None, "ConnectTimeout", "timeout"),
        (503, "HTML", "HTTP status"),
        (410, "", "stale source"),
        (404, "HTML", "missing file"),
        (200, "HTML response", "unsupported format"),
        (403, "HTML response", "access restriction"),
        (429, "", "access restriction"),
        (None, "ambiguous match", "insufficient matching evidence"),
        (200, "", None),
    ],
)
def test_category(status, text, reason):
    assert category(status, text) == reason


def test_digest_parity():
    assert len(INPATIENT) == 38
    assert (
        set(
            re.findall(
                r"'([a-f0-9]{64})'",
                Path("site/app/releases.js")
                .read_text()
                .split("const INPATIENT =")[1]
                .split("]);")[0],
            )
        )
        == INPATIENT
    )
    assert (
        admission_key("MS-DRG", "0470")
        == admission_key("MS-DRG", "470")
        == "MS-DRG-470"
    )
    assert not admission_key("CPT", "0470")
    assert not admission_key("MS-DRG", "1470")


def test_public_policy(tmp_path):
    url = min(PAGES)

    def deny(request):
        assert request.url.path == "/robots.txt"
        return httpx.Response(403)

    with httpx.Client(transport=httpx.MockTransport(deny)) as client:
        events, links = page(url, client, tmp_path)
    assert not links and events[-1][4] == "access restriction"
    assert clean("https://user:pw@example.org/") == ""
    parser = Links(url)
    parser.feed(
        '<a href="/a.json?token=secret">file</a><a href="javascript:void(0)">b</a>'
    )
    assert len(parser.found) == 1
    assert next(iter(parser.found)).endswith("/a.json")


def test_overlap_and_later_success(monkeypatch):
    monkeypatch.setattr("scripts.marketplace_workers.admissions", list)
    db = open_db(":memory:")
    db.executescript("""
    create table lead(plan,url);
    insert into offering values('TX','a','p','i','carrier','net','n','exact','priced',5,4,3,80,10);
    insert into routes values('p','u','product'),('p','u','exact'),('p','v','exact');
    insert into attempts(origin,seq,url,at,status,reason) values
    ('probe',1,'u',1,404,'missing file'),('probe',2,'v',1,404,'missing file');
    """)
    rank(db)
    assert db.execute("select plans,offerings,proxy from impact").fetchone() == (
        1,
        1,
        64,
    )
    db.execute(
        "insert into attempts(origin,seq,url,at,status) values ('fetch',3,'u',2,200)"
    )
    rank(db)
    assert db.execute("select url from failure").fetchall() == [("v",)]
    assert db.execute("select count(*) from attempts").fetchone() == (3,)


def test_restart_and_worker_isolation(monkeypatch, tmp_path):
    from scripts import marketplace_workers as workers

    db = open_db(":memory:")
    db.executescript("""
        create table lead(plan,url);
        create table insurer_index(url);
        insert into offering values('TX','a','p','i','carrier','net','n','exact','priced',5,4,3,80,10);
    """)
    monkeypatch.setattr(workers, "admissions", list)
    monkeypatch.setattr("scripts.wa_storage.data_directory", lambda _: tmp_path)
    monkeypatch.setattr(workers, "OUT", tmp_path)
    bad, good = "a" * 64, "b" * 64
    for digest in (bad, good):
        db.execute("insert into evidence values('p',?,'exact')", (digest,))
        db.execute("insert into asset values(?,'unused',10)", (digest,))
        (tmp_path / digest).mkdir()
        (tmp_path / digest / "meta.json").touch()

    def simulate(stage, key, data):
        if key == bad:
            raise ValueError("unsupported JSON")
        return {"plans": ["p"]}

    monkeypatch.setattr(workers, "check", simulate)
    rank(db)
    workers.work(db, tmp_path, 2)
    db.execute("update job set status='running' where stage='match'")
    rank(db)
    workers.work(db, tmp_path, 10)
    assert db.execute(
        "select stage,status from job where key=? order by stage", (good,)
    ).fetchall() == [("match", "done"), ("parse", "done"), ("verify", "done")]
    assert db.execute("select reason from job where key=?", (bad,)).fetchone() == (
        "unsupported format",
    )
    rank(db)
    assert workers.work(db, tmp_path, 10)["completed_attempts"] == 0


def test_literal_download_link():
    parser = Links(min(PAGES))
    parser.feed("""<script>const f = '<a href="https://example.org/2026-12_in-network-rate.zip">file</a>';
    const g = '<a href="https://example.org/2026-12_allowed-amounts.json">file</a>';</script>""")
    assert parser.found == {"https://example.org/2026-12_in-network-rate.zip"}


def test_empty_unweighted_plans_remain_discoverable(monkeypatch):
    monkeypatch.setattr("scripts.marketplace_workers.admissions", list)
    db = open_db(":memory:")
    db.executescript("""
    create table lead(plan,url);
    insert into lead values('p','u'),('p','u'),('q','v');
    insert into offering values('IL','a','p','i','carrier',null,'n',null,'missing route',0,0,0,0,10),
      ('IL','b','q','i','carrier',null,'n',null,'missing route',0,0,0,1,10);
    """)
    rank(db)
    assert db.execute("select sum(potential) from gap").fetchone() == (1,)
    assert db.execute(
        "select key from job where priority>0 order by priority desc"
    ).fetchall() == [("v",), ("u",)]
