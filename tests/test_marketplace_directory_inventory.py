import io
import json
import sqlite3

import pytest

from scripts import marketplace_directory_inventory as inventory


@pytest.fixture
def db(monkeypatch):
    con = sqlite3.connect(":memory:")
    con.execute("pragma foreign_keys=on")
    first = "clinicians-0123456789abcdef"
    second = "clinicians-0123456789abcdee"
    path = str(inventory.ROOT / "raw/parity20") + "/"
    manifest = ["name,source,bytes,sha256,status,batch,check,path"]
    checks = ["file,kind,records,eligible,year_id_pairs,check"]
    records = []
    for i, name in enumerate((first, second)):
        digest = str(i) * 64
        manifest.append(
            f"{name},https://example.org/dir?signature=abc,123,{digest},other,directory,ok,{path + name}"
        )
        checks.append(f"{path + name},clinicians,15,13,2,ok")
        records.append(
            [
                path + name,
                "clinicians",
                15,
                13,
                ["2026:12345TX0010001", "2027:12345TX0010002"],
                "ok",
            ]
        )
    manifest.append(
        "provider-0123456789abcdef,https://example.org/blocked,,,403,extra-directory,403,"
    )
    source = {
        "manifest.csv": "\n".join(manifest),
        "directory-checks.csv": "\n".join(checks),
        "verified.jsonl": json.dumps([path + first, "clinicians", 0, 0, [], "invalid"]),
        "retryresults.jsonl": "\n".join(map(json.dumps, records)),
    }
    monkeypatch.setattr(
        inventory, "metadata", lambda name: io.StringIO(source.get(name, ""))
    )
    yield con, source
    con.close()


def test_metadata_only(db):
    con, _ = db
    con.execute("begin")
    summary = inventory.apply(con)
    assert summary == inventory.apply(con)
    assert summary == {
        "files": 3,
        "endpoints": 2,
        "retained": 2,
        "digests": 2,
        "passed_metadata": 2,
        "undated": 3,
        "unknown_http": 2,
        "plan_year_links": 4,
        "plans_2027": 1,
        "issuers_2027": 1,
        "holds": {"access restriction": 1},
        "coverage_credit": 0,
    }
    assert con.execute(
        "select distinct issuer,state,plan from directory_lead where year=2027"
    ).fetchall() == [("12345", "TX", "12345TX0010002")]
    assert con.execute(
        "select distinct url from directory_file where status is null"
    ).fetchall() == [("https://example.org/dir",)]
    assert not con.execute(
        "select name from sqlite_master where name in ('source','asset','attempts')"
    ).fetchall()
    assert con.in_transaction


@pytest.mark.parametrize(
    ("raw", "check", "reason"),
    [
        ("RemoteProtocolError", "specialty only, excluded", "transport error"),
        ("404", "404", "missing file"),
        ("html", "IncompleteJSONError", "unsupported format"),
        ("other", "missing eligible plan links", "insufficient matching evidence"),
        ("other", "specialty only, excluded", "insufficient matching evidence"),
    ],
)
def test_holds(raw, check, reason):
    assert inventory.failure(int(raw) if raw.isdigit() else None, raw, check) == reason


def test_specialty_hold(db):
    con, source = db
    source["manifest.csv"] = source["manifest.csv"].replace(
        ",ok,", ',"specialty only, excluded",', 1
    )
    assert inventory.apply(con)["plan_year_links"] == 2


def test_no_partial_replacement(db):
    con, source = db
    inventory.apply(con)
    source["manifest.csv"] += "\n" + source["manifest.csv"].splitlines()[1]
    with pytest.raises(sqlite3.IntegrityError):
        inventory.apply(con)
    assert con.execute("select count(*) from directory_lead").fetchone() == (4,)


def test_bad_path(db):
    con, source = db
    source["manifest.csv"] = source["manifest.csv"].replace("/raw/", "/raw/../")
    with pytest.raises(ValueError, match="artifact"):
        inventory.apply(con)


def test_missing_source_check(db):
    con, source = db
    source["directory-checks.csv"] = source["directory-checks.csv"].replace(
        ",2,ok", ",3,ok"
    )
    with pytest.raises(ValueError, match="mismatch"):
        inventory.apply(con)


def test_pin(monkeypatch):
    monkeypatch.setattr(inventory, "CATALOG", inventory.Path(__file__).parent)
    monkeypatch.setattr(inventory, "PINS", {inventory.Path(__file__).name: "f" * 64})
    with pytest.raises(ValueError, match="metadata drift"):
        inventory.metadata(inventory.Path(__file__).name)


def test_queue_counts_one_listing_per_digest_across_versions(db):
    from scripts.marketplace_directory_queue import build

    db, _source = db
    db.executescript("""
    create table current_basket(state,canonical_plan,current_services,weight);
    insert into current_basket values ('TX','12345TX0010002',0,10),('TX','12345TX0010002',4,20);
    """)
    result = build(db)
    assert result["matched_digests"] == 2
    assert all(
        r["listings"] == 2 and r["empty_proxy"] == 10 and r["empty"] == 1
        for r in result["top"]
    )
    assert result == build(db)

    review = ("0" * 64, "12345TX0010002", "comparison")
    revised = build(db, [review, review, ("1" * 64, "wrong", "comparison")])
    assert revised["reviewed_digest_plans"] == 1
    assert revised["fully_screened_digests"] == 1
    assert revised["remaining_digest_plans"] == 1
    assert [row["digest"] for row in revised["top"]] == ["1" * 64]
    assert db.execute(
        "select priority from directory_priority where screened=1"
    ).fetchone() == (0,)
