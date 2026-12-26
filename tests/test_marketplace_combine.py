import unittest

import duckdb

from scripts.marketplace_combine import remap


class MergeTests(unittest.TestCase):
    def test_provider_ids_are_local_and_ambiguous_labels_are_held(self):
        with duckdb.connect() as db:
            db.execute("""create table base as from (values
              ('001',2,'North','Town','a'),('001',8,'East','Town','b'),
              ('002',2,'South','City','a')) t(county,provider_id,provider,city,org)""")
            db.execute("""create table extra as from (values
              ('001',8,'North','Town','a'),('001',2,'Wrong','Town','b'),
              ('002',7,'South','Other','a'),('001',0,'South','City','c'),
              ('003',2,'East','Town','b')) t(county,provider_id,provider,city,org)""")
            self.assertEqual(remap(db), 2)
            self.assertEqual(
                db.execute("""select county,old_id,provider_id from mapping
                  order by county,old_id""").fetchall(),
                [("001", 0, 9), ("001", 8, 2), ("003", 2, 0)],
            )
