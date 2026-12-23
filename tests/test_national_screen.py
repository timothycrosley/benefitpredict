import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import duckdb

from scripts import national_prices, national_screen


class ScreenTest(unittest.TestCase):
    def test_county_provider_and_code_scope(self):
        with tempfile.TemporaryDirectory() as tmp, duckdb.connect() as db:
            folder = Path(tmp)
            fixtures = {
                "registry": """select '1000000001' npi,'FL' state,'12001' county,'Gainesville' city,
                           '207Q00000X' tax,'1' kind, '' organization""",
                "providers": """select 1 provider_group_id, '1000000001' npi,'Example clinic' business_name, '123456789' tin""",
                "rate_providers": """select 1 rate_group_id,1 provider_group_id""",
                "rates": """select 1 rate_group_id, 'CPT' billing_code_type, 'professional' billing_class,
                         '11' service_codes,* from (values
                         ('99213',20,'negotiated',''),('99213',22,'negotiated','TC'),
                         ('99213',0,'negotiated',''),('99213',50,'percentage',''),
                         ('D0120',30,'negotiated','')) t(billing_code,negotiated_rate,negotiated_type,modifiers)""",
            }
            for name, query in fixtures.items():
                db.execute(
                    f"copy ({query}) to ? (format parquet)",
                    [str(folder / (name + ".parquet"))],
                )
            with patch.object(national_screen, "REG", folder):
                for state, n in [("FL", 1), ("TX", 0)]:
                    result = national_screen.screen(
                        db, state, folder, folder / (state + ".parquet")
                    )
                    self.assertEqual(result, (n, n, n))
            with patch.object(national_prices, "REG", folder):
                for state, n in [("FL", 1), ("TX", 0)]:
                    dest = folder / (state + "-price.parquet")
                    national_prices.calculate(db, state, folder, dest, False)
                    self.assertEqual(
                        db.execute(
                            "select code,cents from read_parquet(?)", [str(dest)]
                        ).fetchall(),
                        [("99213", 2000)] * n,
                    )

    def test_weighted_median_deduplicates_npis_and_preserves_basis(self):
        # NPI 1 belongs to both referenced groups in rate set 1. Sets 1 and 2
        # have equal weight, so the result should be the midpoint of the prices.
        with tempfile.TemporaryDirectory() as tmp, duckdb.connect() as db:
            folder = Path(tmp)
            fixtures = {
                "registry": """select npi,'FL' state,'12001' county,'Gainesville' city,
                    '207Q00000X' tax,'1' kind,'' organization
                    from (values ('1000000001'),('1000000002')) t(npi)""",
                "providers": """select *, 'Example' business_name, '123456789' tin
                    from (values (1,'1000000001'),(2,'1000000001'),(3,'1000000002'))
                    as t(provider_group_id,npi)""",
                "rate_providers": """select * from (values (1,1),(1,2),(2,3),(3,3),(4,3))
                    as t(rate_group_id,provider_group_id)""",
                "rates": """select '99213' billing_code, 'CPT' billing_code_type,
                    '11' service_codes, '' modifiers, * from (values
                    (1,20,'negotiated','professional'),(2,40,'negotiated','professional'),
                    (3,80,'fee schedule','both'), (4,70,'negotiated','institutional'))
                    t(rate_group_id,negotiated_rate,negotiated_type,billing_class)""",
            }
            for name, query in fixtures.items():
                db.execute(
                    f"copy ({query}) to ? (format parquet)",
                    [str(folder / (name + ".parquet"))],
                )
            with patch.object(national_prices, "REG", folder):
                dest = folder / "result.parquet"
                national_prices.calculate(db, "FL", folder, dest, False)
                self.assertEqual(
                    db.execute(
                        "select basis,cents from read_parquet(?) order by basis",
                        [str(dest)],
                    ).fetchall(),
                    [("fee schedule", 8000), ("negotiated", 3000)],
                )
