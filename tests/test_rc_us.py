import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import duckdb

from scripts import rc_us as us


class USPrices(unittest.TestCase):
    def test_file_isolation_and_negotiated_amounts(self):
        with tempfile.TemporaryDirectory(dir="build") as tmp, duckdb.connect() as db:
            root = Path(tmp)
            registry = root / "registry.parquet"
            db.execute(f"""copy (select * from (values
              ('1','WA','53033','SEATTLE','98101','207Q00000X'),
              ('2','WA','53033','SEATTLE','98102','207Q00000X'),
              ('3','WA','53033','SEATTLE','98103','111N00000X'))
              as t(npi,state,county,city,postal,tax)) to '{registry}' (format parquet)""")
            with patch.multiple(
                us,
                ROOT=root,
                WA=root,
                REG=registry,
                STATES=["WA"],
                NETWORKS={"Choice-Plus": 8, "Core": 579},
                check=lambda: None,
                connect=lambda: db,
            ):
                for i, net in enumerate(us.NETWORKS):
                    folder = root / net
                    folder.mkdir()
                    name = us.source(net)
                    audit = root / "norm" / name / "audit.json"
                    audit.parent.mkdir(parents=True)
                    audit.write_text(json.dumps({"sha256": net}))
                    (folder / "source.json").write_text(
                        json.dumps({"sha256": net, "filename": name, "codes": us.CODES})
                    )
                    db.execute(f"""copy (select * from (values
                       (1,'Clinic {i}','{i + 1}'),(1,'Unqualified','3'))
                       t(provider_group_id,business_name,npi)) to '{folder}/providers.parquet' (format parquet);
                       copy (select 1 provider_group_id,1 rate_group_id)
                         to '{folder}/rate_providers.parquet' (format parquet);
                       copy (select 1 rate_group_id,'99213' billing_code,'CPT' billing_code_type,'professional' billing_class,*
                       from (values ('negotiated',100.0,'','11'),('negotiated',130.0,'','11'),
                          ('negotiated',90.0,'','CSTM-00'),('negotiated',4.0,'26','11'),
                          ('percentage',42.0,'','11'),('negotiated',2.0,'','21'))
                       t(negotiated_type,negotiated_rate,modifiers,service_codes))
                       to '{folder}/rates.parquet' (format parquet)""")
                us.build()
                web = root / "candidate/web/WA"
                providers = us.read(web / "providers.json.gz")
                self.assertEqual([p[0] for p in providers], ["Clinic 0", "Clinic 1"])
                rows = us.read(web / "99213.json.gz")
                self.assertEqual(
                    sorted(rows),
                    sorted(
                        [
                            [i, 1 << i, setting, cents]
                            for i in range(2)
                            for setting, cents in [
                                ("11", 10000),
                                ("11", 13000),
                                ("CSTM-00", 9000),
                            ]
                        ]
                    ),
                )
