import sqlite3
import unittest

from scripts.discovery_rx_overlap import audit


class TestOverlap(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
        create table current_basket(plan,county,state,issuer,canonical_plan);
        create unique index listing_lookup on current_basket(plan,county);
        create table identity_change(state,county,original,plan,issuer);
        create table directory_file(name,kind,declared_sha,url,records);
        create table directory_lead(name,state,issuer,plan,year);
        create index directory_plan on directory_lead(state,year,plan);
        insert into current_basket values('12345IA0010001','19001','IA','12345','12345IA0010001'),
        ('local','19003','IA','local','12345IA0010002');
        insert into identity_change values('IA','19003','local','12345IA0010002','12345');
        """)

    def add(self, name, digest, plan, kind="rx", year=2027):
        self.db.execute(
            "insert into directory_file values(?,?,?,?,1)",
            (name, kind, digest * 64, "same URL"),
        )
        self.db.execute(
            "insert into directory_lead values(?,'IA','12345',?,?)", (name, plan, year)
        )

    def test_collisions(self):
        self.add("a", "a", "12345IA0010001")
        self.add("again", "a", "12345IA0010001")
        self.add("b", "b", "12345IA0010001")
        self.add("old", "c", "12345IA0010001", year=2026)
        self.add("separate", "d", "12345IA0010001", kind="pharmacies")
        self.add("alias", "e", "12345IA0010002")
        self.add("different_product", "f", "12345IA0020001")
        self.add("p", "0", "12345IA0020002", kind="plan")
        r = audit(self.db)
        rows = r["markets"]["rx:IA:12345"]
        self.assertEqual(rows["12345IA0010001"]["digests"], ["a" * 64, "b" * 64])
        self.assertEqual(rows["12345IA0010002"]["alias"], 1)
        self.assertEqual(rows["12345IA0020001"]["direct"], 0)
        self.assertEqual(rows["12345IA0020002"]["digests"], [])
        self.assertEqual(r["counts"]["rx"]["listings"], 2)
        self.assertEqual(r["counts"]["rx"]["multi_digest_listings"], 1)
        self.assertEqual(len(r["shared_urls"]), 1)
        self.assertEqual(len(r["files"]), 6)

    def test_wrong_county(self):
        self.add("c", "a", "12345IA0010002")
        self.db.execute("update identity_change set county='19001'")
        self.assertEqual(audit(self.db)["counts"]["rx"]["current"], 0)

    def test_wrong_issuer(self):
        self.add("bad", "a", "11111IA0010001")
        with self.assertRaises(ValueError):
            audit(self.db)
