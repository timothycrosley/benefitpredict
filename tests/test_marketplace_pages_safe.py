"""Offline policy and provenance checks for public index discovery."""

import gzip
import json

import httpx
import pytest

from scripts import marketplace_pages as pages
from scripts.marketplace_discovery import open_db

BASE = "12345TX0010001"
URL = "https://issuer.example/toc.json"
RATE = "https://issuer.example/rate.json"


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(pages.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(pages.time, "sleep", lambda n: now.__setitem__(0, now[0] + n))
    monkeypatch.setattr(pages, "load_toc_indexes", lambda: [URL])
    return now


def toc(plans):
    return json.dumps(
        {
            "reporting_structure": [
                {
                    "reporting_plans": [
                        {
                            "plan_id": pid,
                            "plan_id_type": "HIOS",
                            "plan_market_type": market,
                        }
                        for pid, market in plans
                    ],
                    "in_network_files": [{"location": RATE}],
                }
            ]
        }
    ).encode()


def db_for_index():
    db = open_db(":memory:")
    db.executescript("""
        create table insurer_index(url,sha,issuers,entity,updated);
        create table disclosure(id,url,sha,sid,primary key(id,url,sha,sid)) without rowid;
        create table page_review(parent,url,sha,decision,primary key(parent,url,sha)) without rowid;
        insert into offering values('TX','48201','12345TX0010001','12345','Example','net','N','exact','priced',0,0,0,10,256);
        insert into source values('https://issuer.example/rate.json','existing');
        insert into asset values('existing','local',1);
    """)
    return db


@pytest.mark.parametrize(
    "location",
    [
        "/private",
        "https://other.example/public",
        "http://issuer.example/public",
        "https://issuer.example:444/public",
    ],
)
def test_no_request_to_restricted_redirect(location, tmp_path):
    paths = []

    def mock(request):
        paths.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private")
        return httpx.Response(302, headers={"Location": location})

    with httpx.Client(
        transport=httpx.MockTransport(mock), follow_redirects=True
    ) as client:
        events, links = pages.page(URL, client, tmp_path, {URL})
    assert paths == ["/robots.txt", "/toc.json"]
    assert events[-1][4] == "access restriction"
    assert not links


def test_redirect_host_requires_own_robots(tmp_path):
    requests = []

    def mock(request):
        requests.append((request.url.host, request.url.path))
        if request.url.host == "cdn.bcbstx.com":
            return httpx.Response(403)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(302, headers={"Location": "https://cdn.bcbstx.com/final"})

    with httpx.Client(transport=httpx.MockTransport(mock)) as client:
        events, links = pages.page("https://www.bcbstx.com/asomrf", client, tmp_path)
    assert requests[-1] == ("cdn.bcbstx.com", "/robots.txt")
    assert events[-1][4] == "access restriction"
    assert not links


def test_toc_robots_prior_refusal_and_pacing(tmp_path, clock):
    db = db_for_index()
    seen = []

    def mock(request):
        seen.append((request.url.path, clock[0]))
        if request.url.path == "/robots.txt":
            return httpx.Response(
                200, text="User-agent: *\nDisallow: /toc.json\nCrawl-delay: 5"
            )
        return httpx.Response(200, text="hello")

    with httpx.Client(transport=httpx.MockTransport(mock)) as client:
        session = pages.PublisherSession(client, db)
        session.fetch("https://issuer.example/a", "page", 1024)
        session.fetch("https://issuer.example/b", "page", 1024)
        assert (
            pages.discover_indexes(db, client, tmp_path, session=session)[
                "discovered_links"
            ]
            == 0
        )
        db.execute("update attempts set origin='prior' where stage='toc'")
        assert pages.discover_indexes(db, client, tmp_path)["checked_tocs"] == 0
    assert seen == [("/robots.txt", 0), ("/a", 5), ("/b", 10)]
    assert db.execute("select reason from attempts where stage='toc'").fetchone() == (
        "access restriction",
    )


def test_no_variant_product_or_missing_market_promotion(tmp_path):
    db = db_for_index()
    hold = [BASE + "-00", BASE + "06", BASE + "-01", BASE[:10]]
    payload = toc(
        [(pid, "individual") for pid in [*hold, BASE + "XYZ"]]
        + [(BASE, "group"), (BASE, None), (BASE, "")]
    )

    def mock(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, content=gzip.compress(payload))

    with httpx.Client(transport=httpx.MockTransport(mock)) as client:
        assert pages.discover_indexes(db, client, tmp_path)["discovered_links"] == 0
    assert sorted(row[0] for row in db.execute("select id from toc_lead")) == sorted(
        hold
    )
    for table in ("routes", "disclosure", "evidence"):
        assert not db.execute(f"select 1 from {table}").fetchall()


def test_compressed_expansion_limited():
    body = toc([(BASE, "individual")]) + b" " * 10000
    with pytest.raises(ValueError, match="decompressed"):
        pages.parse_toc_index(gzip.compress(body), {BASE}, set(), max_bytes=500)


def test_quarantine_legacy_preserves_other_evidence():
    db = db_for_index()
    for basis in ("discovered index product", "discovered index ID", "exact"):
        db.execute("insert into routes values(?,?,?)", (BASE, RATE, basis))
        db.execute("insert into evidence values(?,?,?)", (BASE, "existing", basis))
    pages.quarantine_legacy(db)
    pages.quarantine_legacy(db)
    assert db.execute("select count(*) from toc_hold").fetchone() == (4,)
    for table in ("routes", "evidence"):
        assert db.execute(f"select basis from {table}").fetchall() == [("exact",)]


def test_legacy_receipts_cannot_seed_new_routes():
    db = db_for_index()
    db.execute("insert into routes values(?,?,?)", (BASE, RATE, "discovered index ID"))
    db.execute(
        "insert into attempts values ('public',1,?,'toc',0,200,null,'','legacy',1,1)",
        (URL,),
    )
    db.executemany(
        "insert into disclosure values(?,?,?,0)",
        [(BASE, RATE, "legacy"), (BASE, RATE, "independent")],
    )
    pages.quarantine_legacy(db)
    assert db.execute("select sha from disclosure").fetchall() == [("independent",)]
    assert db.execute("select sha from toc_disclosure_hold").fetchall() == [("legacy",)]
