"""Small offline fixtures exercise the expanded release independently of the private mirror."""

import gzip
import json
import os
import subprocess

import duckdb
import pytest

from scripts import broad_roster, broad_web
from scripts.broad_release import snapshots
from scripts.national_prices import CODES


def test_extension_uses_washington_rules_without_replacing_estimator_units():
    assert all(not broad_roster.code_rules(c) for c in CODES)
    for code, system, raw in [
        ("00142", "CPT", "00142"),
        ("27447", "CPT", "27447"),
        ("J1745", "HCPCS", "J1745"),
        ("MS-DRG-470", "MS-DRG", "470"),
    ]:
        rules = broad_roster.code_rules(code)
        assert rules and rules == broad_roster.wa.rules(system, raw)
    for code in ["D2345", "j1745", "470", "MS-DRG-1", "MS-DRG-１２３", "ABC", "../bad"]:
        assert not broad_roster.code_rules(code)


@pytest.mark.parametrize("chunked", [False, True])
def test_snapshots_preserve_source_namespace_and_distinct_units(tmp_path, chunked):
    with duckdb.connect() as db:
        db.execute("""create table mapping as from (values
            (1,0,0,1,2,date '2026-01-01',false),
            (2,0,0,1,2,date '2026-02-01',false),
            (3,0,1,2,2,date '2026-02-01',true)
        ) t(sid,id,oid,nid,size,snapshot,uncertain)""")
        db.execute("""create table units as from (values
            (1,0,'J1745','injection','','negotiated',100),
            (1,0,'J1745','injection','','derived',200),
            (2,0,'J1745','injection','','negotiated',300),
            (3,0,'J1745','injection','','negotiated',400),
            (3,1,'J1745','injection','','negotiated',500)
        ) t(sid,id,code,role,modifier,basis,cents)""")
        snapshots(db, tmp_path if chunked else None)
        assert db.execute(
            "select sid,nid,cents from candidates order by sid"
        ).fetchall() == [(1, 1, 200), (2, 1, 300), (3, 2, 400)]


def test_complete_codes_in_hashed_blocks(tmp_path, monkeypatch):
    monkeypatch.setattr(broad_web, "BLOCK_ROWS", 3)
    with duckdb.connect() as db:

        def rows():
            return db.execute(
                "from (values ('00142','[1]'), ('J1745','[2]'), ('J1745','[3]'), ('MS-DRG-470','[4]'))"
            )

        plan = [("00142", 1, ""), ("J1745", 2, ""), ("MS-DRG-470", 1, "")]
        parts, hashes = broad_web.blocks(rows(), plan, tmp_path)
        assert parts == {"00142": [1, 0], "J1745": [2, 0], "MS-DRG-470": [1, 1]}
        for i, expected in enumerate(
            [{"00142": [[1]], "J1745": [[2], [3]]}, {"MS-DRG-470": [[4]]}]
        ):
            path = tmp_path / f"part-{i}.json.gz"
            assert broad_web.hashfile(path) == hashes[i]
            assert json.loads(gzip.decompress(path.read_bytes())) == expected
        with pytest.raises(ValueError, match="extra rows"):
            broad_web.blocks(rows(), plan[:-1], tmp_path)
        with pytest.raises(ValueError, match="order or count"):
            broad_web.blocks(rows(), plan[1:], tmp_path)


@pytest.mark.skipif(
    not os.getenv("BP_BREADTH_READER"), reason="requires compiled breadth reader"
)
def test_reader_from_normalized_tables(tmp_path, monkeypatch):
    monkeypatch.setattr(broad_roster, "REG", tmp_path)
    work = tmp_path / "work"
    (work / "prices").mkdir(parents=True)
    digest = "c" * 64
    source = tmp_path / digest
    source.mkdir()
    with duckdb.connect() as db:

        def table(path, values, names):
            db.execute(
                "copy (from (values "
                + values
                + ") t("
                + names
                + ")) to ? (format parquet, compression zstd)",
                [str(path)],
            )

        table(
            tmp_path / "registry.parquet",
            "('1000000001','2','48201','Town','282N','Test hospital'),('1000000011','1','48201','Town','207L','Anesthesia group')",
            "npi,kind,county,city,tax,organization",
        )
        broad_roster.setup(db, work / "registry.parquet")
        table(
            source / "providers.parquet",
            "(0::bigint,'','','1000000001'),(1::bigint,'','','1000000011')",
            "provider_group_id,business_name,tin,npi",
        )
        table(
            source / "rate_providers.parquet",
            "(0::bigint,0::bigint),(1::bigint,1::bigint)",
            "rate_group_id,provider_group_id",
        )
        table(
            source / "rates.parquet",
            """
          (0::bigint,'470','MS-DRG','institutional','negotiated',1200::double,'','21'),
          (0,'470','MS-DRG','institutional','negotiated',1300,'','11'),
          (0,'470','MS-DRG','institutional','percentage',1400,'','21'),
          (0,'D1234','HCPCS','professional','negotiated',99,'','11'),
          (0,'J1745','HCPCS','professional','derived',55,'','11'),
          (0,'J1745','HCPCS','professional','derived',0,'','11'),
          (0,'J1745','HCPCS','professional','derived',77,'26','11'),
          (1,'J1745','HCPCS','professional','negotiated',88,'','11'),
          (1,'00142','CPT','professional','fee schedule',150,'','22')""",
            "rate_group_id,billing_code,billing_code_type,billing_class,negotiated_type,negotiated_rate,modifiers,service_codes",
        )
    (work / "jobs.json").write_text(
        json.dumps([[digest, 9, {"TX": [False, ["48201"]]}, 2, 2]])
    )
    roles = list(broad_roster.ROLES)
    rules = {
        c: [[roles.index(r), m, p] for r, m, p in broad_roster.code_rules(c)]
        for c in ["00142", "MS-DRG-470", "J1745"]
    }
    (work / "rules.json").write_text(
        json.dumps([roles, sorted(broad_roster.wa.web._BENIGN), rules])
    )
    subprocess.run([os.environ["BP_BREADTH_READER"], tmp_path, work, "3"], check=True)
    with gzip.open(work / "prices" / digest / "rates.tsv.gz", "rt") as f:
        assert sorted(line.strip().split("\t") for line in f) == [
            ["0", "J1745", "injection", "", "derived", "5500"],
            ["0", "MS-DRG-470", "facility", "", "negotiated", "120000"],
            ["1", "00142", "anesthesia", "", "fee schedule", "15000"],
        ]


def test_readback_rejects_changed_amounts_even_with_correct_row_count(tmp_path):
    from scripts.broad_verify import COLUMNS, verify_blocks

    path = tmp_path / "prices.parquet"
    with duckdb.connect() as db:
        db.execute(
            """copy (select 'J1745' as code, 'n' as network, '48201' as county,
            7 as provider_id, 'negotiated' as basis, 'injection' as role, '' as modifier,
            [5500] as cents, date '2026-12-01' as snapshot, 'single network' as scope,
            ['digest'] as sources) to ? (format parquet)""",
            [str(path)],
        )
        info = {
            "columns": COLUMNS.split(","),
            "codes": {"J1745": "g1"},
            "parts": {"J1745": [1, 0]},
        }
        block = tmp_path / "part-0.json.gz"
        values = {
            "J1745": [
                [
                    "n",
                    "48201",
                    7,
                    "negotiated",
                    "injection",
                    "",
                    [5500],
                    "2026-12-01",
                    "single network",
                    ["digest"],
                ]
            ]
        }
        raw = broad_web.encode(values)
        broad_web.store(block, raw)
        verify_blocks(db, info, tmp_path, path)
        broad_web.store(block, raw.replace(b"5500", b"5501"))
        with pytest.raises(ValueError, match="changed billing unit"):
            verify_blocks(db, info, tmp_path, path)
