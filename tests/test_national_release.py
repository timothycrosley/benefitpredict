import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import duckdb

from scripts import national_release as release


class ReleaseTest(unittest.TestCase):
    def test_web_matches_parquet_and_rejects_unlinked_rows(self):
        with tempfile.TemporaryDirectory() as tmp, duckdb.connect() as db:
            target = Path(tmp)
            folder = target / "FL"
            folder.mkdir()
            digest = "a" * 64

            def link(db, state):
                db.execute("""create temp table plans as
                  select '12001' county,2027 as year, 'sample' plan_id,
                         'network1' network, 0 ordinal""")
                db.execute(
                    """create temp table files as
                  select 'network1' network, ? digest, date '2026-12-01' snapshot,
                         'provider scope unverified' as scope""",
                    [digest],
                )
                return [digest]

            db.execute(
                """copy (select '99213' code, 'primary' as role, '' modifier,
              'negotiated' basis, 2500 cents, 'Sample LLC' practice,'GAINESVILLE' city,
              'internal only' as org, 5 as size, unnest(['12001','12003']) county)
              to ? (format parquet)""",
                [str(folder / (digest + ".parquet"))],
            )
            with (
                patch.object(release, "link_tables", link),
                patch.object(release, "BASE", target),
            ):
                counts = release.assemble(db, "FL", target, release.Scan(set()))
            self.assertEqual(counts, (1, 1, 1, 1))
            index = json.loads((target / "web/index.json").read_bytes())

            def load(name):
                return json.loads(
                    gzip.decompress((target / "web" / (name + ".json.gz")).read_bytes())
                )

            price = dict(zip(index["columns"], load("99213")[0], strict=True))
            self.assertEqual(price["county"], "12001")
            self.assertEqual(price["scope"], "provider scope unverified")
            self.assertEqual(price["cents"], [2500])
            self.assertNotIn("internal only", str(load("providers")))
            self.assertEqual(price["provider_id"], load("providers")[0]["provider_id"])


def test_historical_catalog_without_current_hios(tmp_path, monkeypatch):
    pid = "77566VT0040001"
    source = tmp_path / "sources.csv"
    source.write_text(
        "state,plan_id,network_name,network_id,network_basis,confidence,evidence,plan_year\n"
        f"VT,{pid},Historic,N1,2026,exact,Verified marketplace ID {pid},2026\n"
    )
    monkeypatch.chdir(tmp_path)
    inventory = tmp_path / "build/pricecheck19/meta.json"
    inventory.parent.mkdir(parents=True)
    inventory.write_text(
        json.dumps({pid: ["VT", "2026", "Issuer", "exact", 0, "", ["abc"]]})
    )
    monkeypatch.setattr(release, "SOURCES", source)
    monkeypatch.setattr(release, "read", lambda _: [])
    mapped, _ = release.routes("VT", {pid: {"Historic"}})
    assert set(mapped) == {(2026, pid)}
    assert mapped[2026, pid][1:] == ("exact", ["abc"], "Historic")
    for names in [{"Another"}, {"Historic", "Another"}, set()]:
        assert not release.routes("VT", {pid: names})[0]
    inventory.write_text(
        json.dumps({pid: ["VT", "2027", "Issuer", "exact", 0, "", ["abc"]]})
    )
    assert not release.routes("VT", {pid: {"Historic"}})[0]
