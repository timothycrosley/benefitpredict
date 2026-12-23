import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import rc_lookup as lookup


class NationalLookup(unittest.TestCase):
    def test_network_state_role_and_amount_are_scoped_together(self):
        with (
            tempfile.TemporaryDirectory(dir="build") as tmp,
            patch.object(lookup, "ROOT", Path(tmp)),
        ):
            lookup.catalog.cache_clear()
            self.addCleanup(lookup.catalog.cache_clear)
            for payer in ("aetna", "bcbs"):
                root = Path(tmp) / payer
                root.mkdir()
                (root / "report.json").write_text(
                    json.dumps({"sha": lookup.REVS[payer]})
                )
                (root / "codes.json").write_text(
                    json.dumps({"99213": ["part-00.parquet"]})
                )
                with lookup.connection() as db:

                    def table(name, cols, rows, root=root):
                        db.execute(
                            f"copy (select * from (values {rows}) as t({cols})) to '{root}/{name}.parquet' (format parquet)"
                        )

                    table(
                        "networks",
                        "net,product,issuer,source_file,source_id,updated",
                        "(1,'First','Test','a','A','2026-10-01'),(10,'First','Test','b','B','2026-10-01'),(3,'Other','Test','c','C','2026-10-01')",
                    )
                    if payer == "aetna":
                        table(
                            "members",
                            "nid,mask",
                            "(1,from_hex('0001')),(2,from_hex('0200')),(3,from_hex('0004'))",
                        )
                    else:
                        table("members", "nid,net", "(1,1),(2,10),(3,3)")
                    table("sets-0", "sid,lids", "(1,[1,2]),(2,[3])")
                    table("lists", "lid,pg", "(1,1),(2,2),(3,3)")
                    table(
                        "formats",
                        "fmt,basis,cls,setting,mods,pos",
                        "(1,'negotiated','professional','outpatient','','11')",
                    )
                    table(
                        "providers-WA",
                        "provider,city,postal,roles,pgs",
                        "('Clinic','Seattle','98101',1,[1,2]),('Wrong role','Seattle','98101',2,[1])",
                    )
                    table(
                        "providers-OR",
                        "provider,city,postal,roles,pgs",
                        "('Other state','Portland','97201',1,[3])",
                    )
                    table(
                        "part-00",
                        "code,sid,nid,fmt,cents,roles",
                        "('99213',1,1,1,3000,1),('99213',1,2,1,3000,1),('99213',1,2,1,4500,1),('99213',1,3,1,500,1),('99213',2,1,1,1000,1)",
                    )
                sources, masks, _, rows = lookup.query(payer, "WA", "99213", 0)
                self.assertEqual([s[0] for s in sources], [1, 10])
                self.assertEqual(
                    [(r[0], r[4], masks[r[5][0]]) for r in rows],
                    [("Clinic", 3000, "201"), ("Clinic", 4500, "200")],
                )
                self.assertEqual(lookup.query(payer, "OR", "99213", 1), [])
                with self.assertRaises(ValueError):
                    lookup.query(payer, "WA", "D0120", 0)
                with self.assertRaises(ValueError):
                    lookup.query(payer, "WA", "99213", -1)
