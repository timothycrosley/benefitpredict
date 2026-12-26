import gzip
import hashlib
import json

import duckdb
import pytest

from scripts.marketplace_nd_competing import check, missing_part


def test_competitors_scoped_by_part_and_office():
    with duckdb.connect(config={"threads": 1}) as d:
        d.execute(
            """create table claims as select 1 part,1 provider_group_id,'n' npi,'b' biller,'99213' code,5000 cents,'primary' as role,'11' pos"""
        )
        d.execute(
            """create table providers as select *, 'ein' tin_type,'business' business_name from (values (1,1,'n','12-3456789'),(2,1,'unrelated','10-0000000'),(2,2,'n','11-1111111'),(2,3,'other','12-3456789'),(2,4,'n','12-3456789')) p(part,provider_group_id,npi,tin)"""
        )
        d.execute(
            """create table rates as select *, '99213' billing_code,'CPT' billing_code_type,'professional' billing_class,'ffs' negotiation_arrangement,'negotiated' negotiated_type,'outpatient' setting,'9999-12-31' expiration_date from (values (1,1,50,'11',''),(2,1,60,'11',''),(2,2,70,'11',''),(2,3,80,'11',''),(2,4,90,'20',''),(2,5,100,'11','AF'),(2,6,110,'11,20','')) r(part,rate_group_id,negotiated_rate,service_codes,modifiers)"""
        )
        d.execute(
            "create table rate_providers as select part,rate_group_id,least(4,rate_group_id) provider_group_id from rates"
        )
        check(d)
        assert d.execute(
            "select amount,npi=other_npi,ein=other_ein from different order by 1"
        ).fetchall() == [(70, True, False), (80, False, True), (110, True, True)]


def test_uncached_part_guard(tmp_path):
    file = tmp_path / "data.gz"
    for basis in ("percentage", "negotiated"):
        data = gzip.compress(
            json.dumps(
                {
                    "in_network": [
                        {
                            "billing_code": "11102",
                            "negotiated_rates": [
                                {
                                    "negotiated_prices": [
                                        {
                                            "billing_class": "institutional",
                                            "negotiated_type": basis,
                                        }
                                    ]
                                }
                            ],
                        }
                    ]
                }
            ).encode()
        )
        file.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        if basis == "percentage":
            assert (
                missing_part(file, digest, {"11102"})["institutional_percentage_rows"]
                == 1
            )
        else:
            with pytest.raises(ValueError, match="additional code overlap"):
                missing_part(file, digest, {"11102"})
