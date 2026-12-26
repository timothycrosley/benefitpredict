import gzip
import json
import sqlite3

import httpx

from scripts.marketplace_billing import queue_routes
from scripts.marketplace_billing_leads import update as update_billing_leads
from scripts.marketplace_discovery import open_db
from scripts.marketplace_pages import (
    PAGES,
    discover_indexes,
    load_publishers,
    page,
    parse_toc_index,
)
from scripts.marketplace_registry import apply_backlog_holds, apply_registry, load_rules
from scripts.marketplace_triage import sample_failure_pattern, triage_backlog
from scripts.marketplace_workers import DEFAULT_STAGES, resolve_stages


def test_billing_priority_favors_large_rosters_over_tiny_single_provider_files(
    monkeypatch, tmp_path
):
    from scripts import marketplace_billing_leads as leads

    monkeypatch.setattr(leads, "DEST", tmp_path)
    report_dir = tmp_path / "score"
    report_dir.mkdir()
    (report_dir / "report.json").write_text(json.dumps({"integrated": {}}))

    tiny_file = tmp_path / "tiny.json.gz"
    large_file = tmp_path / "large.json.gz"
    payload = gzip.compress(
        json.dumps(
            {
                "network_name": ["Statewide Exchange"],
                "tin": {"value": "1000000001", "type": "npi"},
            }
        ).encode()
    )
    tiny_file.write_bytes(payload)
    large_file.write_bytes(payload)

    db = open_db(":memory:")
    db.executescript("""
        create table opportunity(sha primary key, expected real);
        insert into imported values('score', '');
    """)
    db.execute("update imported set version=? where name='score'", (str(report_dir),))
    sha_tiny = "1" * 64
    sha_large = "2" * 64
    db.executemany(
        "insert into asset values(?,?,?)",
        [(sha_tiny, str(tiny_file), 762), (sha_large, str(large_file), 600_000_000)],
    )
    db.executemany(
        "insert into source values(?,?)",
        [
            ("https://example.org/tiny.json.gz", sha_tiny),
            ("https://example.org/large.json.gz", sha_large),
        ],
    )
    db.executemany(
        "insert into offering values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            ("MT", "30001", "11111MT0010001", "11111", "MT Carrier", "net1", "Statewide Exchange", "exact", "priced", 0, 0, 0, 100.0, 256),
            ("KY", "21001", "22222KY0010001", "22222", "KY Carrier", "net2", "Statewide Exchange", "exact", "priced", 0, 0, 0, 100.0, 256),
        ],
    )
    db.executemany(
        "insert into evidence values(?,?,?)",
        [("11111MT0010001", sha_tiny, "exact"), ("22222KY0010001", sha_large, "exact")],
    )
    db.executemany(
        "insert into opportunity values(?,?)",
        [(sha_tiny, 100.0), (sha_large, 100.0)],
    )

    update_billing_leads(db, [(sha_tiny, 1), (sha_large, 100_000_000)])
    ranked = db.execute(
        "select sha, markets, roster_rows, priority from billing_review order by priority desc"
    ).fetchall()
    assert ranked[0][0] == sha_large
    assert ranked[0][3] > ranked[1][3] * 10

    routes = queue_routes(db, limit=10, min_roster_rows=25)
    assert len(routes) == 1
    assert routes[0]["digest"] == sha_large
    assert routes[0]["state"] == "KY"
    assert routes[0]["network"] == "Statewide Exchange"
    assert routes[0]["plans"] == ["22222KY0010001"]


def test_pages_supports_gzip_same_site_redirect_and_rejects_cross_site(tmp_path):
    assert len(load_publishers()) >= 14
    url = "https://www.bcbstx.com/asomrf"
    assert url in PAGES

    html_body = b'<a href="https://www.bcbstx.com/2026-12_index.json.gz">TOC</a>'
    gz_body = gzip.compress(html_body)

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\nCrawl-delay: 0\n")
        if request.url.path == "/asomrf":
            return httpx.Response(
                302, headers={"Location": "https://cdn.bcbstx.com/mrf-landing"}
            )
        if request.url.host == "cdn.bcbstx.com":
            return httpx.Response(
                200,
                content=gz_body,
                headers={"Content-Encoding": "gzip"},
            )
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        events, links = page(url, client, tmp_path)
    assert links == {"https://www.bcbstx.com/2026-12_index.json.gz"}
    assert events[-1][4] is None

    def cross_site(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(302, headers={"Location": "https://evil.example.net/mrf"})

    with httpx.Client(transport=httpx.MockTransport(cross_site)) as client:
        events, links = page(url, client, tmp_path)
    assert not links
    assert events[-1][4] is not None


def test_parse_and_discover_toc_index_matches_individual_hios_plans(
    monkeypatch, tmp_path
):
    monkeypatch.setattr("scripts.marketplace_pages.load_toc_indexes", lambda: ["https://mrf.example.org/toc.json.gz"])
    toc = {
        "reporting_entity_name": "Example Health",
        "last_updated_on": "2026-12-01",
        "reporting_structure": [
            {
                "reporting_plans": [
                    {
                        "plan_id": "12345TX0010001",
                        "plan_id_type": "HIOS",
                        "plan_market_type": "individual",
                    },
                    {
                        "plan_id": "12345TX0010002",
                        "plan_id_type": "HIOS",
                        "plan_market_type": "group",
                    },
                ],
                "in_network_files": [
                    {"location": "https://mrf.example.org/tx-rates.json.gz?sig=abc"}
                ],
            }
        ],
    }
    raw_gz = gzip.compress(json.dumps(toc).encode())
    parsed = parse_toc_index(raw_gz, {"12345TX0010001", "12345TX0010002"}, {"12345TX001"})
    assert parsed["entity"] == "Example Health"
    assert parsed["matches"] == [
        ("12345TX0010001", "https://mrf.example.org/tx-rates.json.gz", 0)
    ]

    db = open_db(":memory:")
    db.executescript("""
        create table insurer_index(url,sha,issuers,entity,updated);
        create table disclosure(id,url,sha,sid,primary key(id,url,sha,sid)) without rowid;
        create table page_review(parent,url,sha,decision,primary key(parent,url,sha)) without rowid;
        insert into offering values('TX','48201','12345TX0010001','12345','Example','net','N','exact','priced',0,0,0,10,256);
        insert into page_review values('https://example.org/mrf','https://mrf.example.org/toc.json.gz','abc','review file');
    """)

    def toc_handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, content=raw_gz)

    with httpx.Client(transport=httpx.MockTransport(toc_handler)) as client:
        stats = discover_indexes(db, client, tmp_path)
    assert stats == {"checked_tocs": 1, "discovered_links": 1}
    assert db.execute("select plan,url,basis from routes").fetchall() == [
        ("12345TX0010001", "https://mrf.example.org/tx-rates.json.gz", "individual base TOC lead")
    ]


def test_triage_classifies_patterns_and_is_incremental(tmp_path):
    pct_file = tmp_path / "pct.json.gz"
    pct_file.write_bytes(
        gzip.compress(
            b'{"in_network":[{"billing_code_type":"CPT","negotiated_rates":[{"negotiated_prices":[{"negotiated_type":"percentage","billing_class":"professional"}]}]}]}'
        )
    )
    inst_file = tmp_path / "inst.json"
    inst_file.write_bytes(
        b'{"in_network":[{"billing_code_type":"MS-DRG","negotiated_rates":[{"negotiated_prices":[{"negotiated_type":"negotiated","billing_class":"institutional"}]}]}]}'
    )
    html_file = tmp_path / "err.json"
    html_file.write_bytes(b"<!DOCTYPE html><html>Access Denied</html>")
    zero_file = tmp_path / "zero.json"
    zero_file.write_bytes(
        b'{"in_network":[{"billing_code_type":"CPT","negotiated_rates":[{"negotiated_prices":[{"negotiated_type":"FFS","negotiated_rate":0.0,"billing_class":"Professional"}]}]}]}'
    )
    fk_file = tmp_path / "broken_fk.json"
    fk_file.write_bytes(
        b'{"provider_references":[{"provider_group_id":100}],"in_network":[{"negotiated_rates":[{"provider_references":[999],"negotiated_prices":[{"negotiated_type":"fee schedule","negotiated_rate":50.0}]}]}]}'
    )

    assert sample_failure_pattern(pct_file)[0] == "percentage_or_per_diem_only"
    assert sample_failure_pattern(inst_file)[0] == "institutional_only_in_sample"
    assert sample_failure_pattern(html_file)[0] == "html_instead_of_json"
    assert sample_failure_pattern(zero_file)[0] == "zero_dollar_rates_only"
    assert sample_failure_pattern(fk_file)[0] == "broken_provider_fk_in_sample"
    assert sample_failure_pattern(tmp_path / "nope.json")[0] == "missing_file"

    db = open_db(":memory:")
    db.executescript("""
        create table review(sha primary key, finding, warnings, format);
        create table opportunity(sha primary key, plans, offerings, expected real);
    """)
    db.executemany(
        "insert into asset values(?,?,?)",
        [
            ("a" * 64, str(pct_file), 1000),
            ("b" * 64, str(inst_file), 2000),
            ("c" * 64, str(pct_file), 3000),
        ],
    )
    db.executemany(
        "insert into review values(?,?,?,?)",
        [
            ("a" * 64, "no qualifying dollar price", "", "ok"),
            ("b" * 64, "no in-scope code", "", "ok"),
            ("c" * 64, "price found", "", "ok"),
        ],
    )
    db.executemany(
        "insert into opportunity values(?,?,?,?)",
        [
            ("a" * 64, 5, 50, 120.5),
            ("b" * 64, 2, 20, 40.0),
            ("c" * 64, 9, 90, 999.0),
        ],
    )

    first = triage_backlog(db, limit=10, max_workers=2, out_dir=tmp_path)
    assert first["newly_probed"] == 2
    assert first["total_probed"] == 2
    assert (tmp_path / "triage-summary.csv").is_file()
    assert (tmp_path / "triage.json").is_file()

    second = triage_backlog(db, limit=10, max_workers=2, out_dir=tmp_path)
    assert second["newly_probed"] == 0
    assert second["total_probed"] == 2


def test_declarative_rules_registry_applies_holds(tmp_path):
    default_rules = load_rules()
    assert default_rules["schema_version"] == 1
    assert len(default_rules["product_route_allowlist"]) >= 4

    rules_file = tmp_path / "rules.json"
    rules_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "holds": [
                    {
                        "id": "demo-hold",
                        "scope": "network",
                        "state": "FL",
                        "issuer": "19898",
                        "network": "net-fl-1",
                        "reason": "Group market only.",
                        "next_action": "Verify individual market route.",
                    }
                ],
                "product_route_allowlist": [],
                "supplements": [],
            }
        )
    )
    db = open_db(":memory:")
    db.execute("create table next_review(state text, network text, next_action text)")
    db.execute("insert into next_review values('FL', 'net-fl-1', 'old action')")

    res = apply_registry(db, rules_file)
    assert res["holds_applied"] == 1
    updated = apply_backlog_holds(db)
    assert updated == 1
    assert db.execute("select next_action from next_review").fetchone() == (
        "Verify individual market route.",
    )


def test_worker_stage_scaling():
    assert resolve_stages() == DEFAULT_STAGES
    assert DEFAULT_STAGES["retrieve"] >= 6
    assert DEFAULT_STAGES["verify"] >= 6
    assert resolve_stages(3) == {k: 3 for k in DEFAULT_STAGES}
    assert resolve_stages({"retrieve": 8}) == {"retrieve": 8}
