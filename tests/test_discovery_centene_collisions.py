"""Ensure multi-price competitors survive both Centene projections until conflict checks."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from scripts.discovery_centene_office import CONFIG, isolated, selected
from scripts.discovery_centene_targets import projected, provider_table, unique_rows


def sample(db, path, other_npi, second_pos):
    (path / "groups.json").write_text(
        json.dumps({"1": ["Exchange GA"], "2": ["Exchange GA"]})
    )
    db.execute("""create table providers as select 1 provider_group_id,'123456789' tin, 'P' npi,
       'Group' business_name, 'ein' tin_type""")
    db.execute(
        "insert into providers values (2,'12-3456789',?,'Group','ein')", [other_npi]
    )
    db.execute(
        "create table rate_providers as select 1 provider_group_id, 100 rate_group_id union all select 2,200"
    )
    db.execute("""create table rates as select 100 rate_group_id, '99213' billing_code, 'CPT' billing_code_type,
       'professional' billing_class, 'negotiated' negotiated_type, 50.0::double negotiated_rate,
       '' modifiers, 'outpatient' setting, 'ffs' negotiation_arrangement, '12/31/9999' expiration_date,
       '11' service_codes""")
    db.execute(
        """insert into rates values (200,'99213','CPT','professional','negotiated',80,'','outpatient','ffs','12/31/9999',?),
(200,'99213','CPT','professional','negotiated',90,'','outpatient','ffs','12/31/9999','22')""",
        [second_pos],
    )
    for table in ("providers", "rates", "rate_providers"):
        db.execute(
            f"copy {table} to ? (format parquet)", [str(path / (table + ".parquet"))]
        )


class Collision(unittest.TestCase):
    def check_overlap(self, npi, pos, overlap):
        root = Path("build")
        root.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=root) as name, duckdb.connect(config=CONFIG) as db:
            path = Path(name)
            sample(db, path, npi, pos)
            candidates = selected(db, path, "Exchange GA", ["P", npi])
            self.assertEqual(len(list(isolated(candidates))), int(not overlap))
            if overlap:
                self.assertEqual({r["multiplicity"] for r in candidates}, {1, 2})
                # This deliberately unsafe ordering illustrates the false positive.
                self.assertEqual(
                    len(
                        list(
                            isolated([r for r in candidates if r["multiplicity"] == 1])
                        )
                    ),
                    1,
                )
            provider_table(db, path, ["P"])
            for groups in (None, {1: ["Exchange GA"], 2: ["Exchange GA"]}):
                terms = projected(db, path, groups)
                self.assertEqual(bool(unique_rows(db, terms)), not overlap)
            # A second schedule on a separate network cannot invalidate this label.
            self.assertEqual(
                len(unique_rows(db, projected(db, path, {1: ["Exchange GA"]}))["P"]), 1
            )

    def test_same_person(self):
        self.check_overlap("P", "11", True)

    def test_other_person_same_ein(self):
        self.check_overlap("Q", "11,22", True)

    def test_missing_pos_competes(self):
        self.check_overlap("P", "", True)

    def test_non_overlapping(self):
        self.check_overlap("Q", "19", False)
