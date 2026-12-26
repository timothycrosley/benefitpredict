import json

import duckdb
import pytest

from scripts import broad_roster as broad
from scripts import marketplace_bcbstx_verify as tx
from scripts import marketplace_floridablue_verify as fl


@pytest.fixture
def db():
    with duckdb.connect(
        config={"threads": 1, "max_temp_directory_size": "0GB"}
    ) as connection:
        yield connection


def test_mask_by_entity_and_token(db, tmp_path, monkeypatch):
    monkeypatch.setattr(broad, "REG", tmp_path)
    db.execute(
        """copy (from (values
      (1,'1','282N00000X 207R00000X'),
      (2,'2','282N00000X 207R00000X'),
      (3,'1','282N00000X'),
      (4,'1','282N00000X 207T00000X')
     ) t(npi,kind,tax) cross join (select '48085' county,'ALLEN' city,'' organization)) to ? (format parquet)""",
        [str(tmp_path / "registry.parquet")],
    )
    path = tmp_path / "masked.parquet"
    broad.setup(db, path)
    masks = dict(
        db.execute("select npi,mask from read_parquet(?)", [str(path)]).fetchall()
    )
    neuro = 1 << list(broad.ROLES).index("neuro")
    primary = 1 << list(broad.ROLES).index("primary")
    assert masks[1] & primary and not masks[1] & neuro
    assert masks[2] & neuro
    assert masks[3] == 0
    assert masks[4] & neuro


def test_tx_selection_keeps_denominator_and_alternative(db):
    db.execute("""create table roster as select 1 ein,i npi,'48085' county,1 provider_id,
      case i when 2 then '282N00000X 207T00000X' else '282N00000X' end tax,
      '1' kind,date '2026-12-07' as_of,'A' shard,true city_match from range(1,6) t(i);
      insert into roster select 2,i,'48121',2,if(i=7,'207T00000X','282N00000X'),'1',
        date '2026-12-07','A',true from range(6,12) t(i);
      insert into roster values (3,12,'48439',3,'282N00000X','2',date '2026-12-07','A',true);
      create table applicable as select '64721' code,'neuro' as role,40713 cents,1 rate_group_id,date '2999-12-31' expires,'22' service_codes;
      create table target as select distinct county,provider_id,code,role,cents from roster cross join applicable;
      create table catalog as select distinct county,1 plan_id,'BAV' network from roster;
      create table members as select ein,npi,1 provider_group_id from roster;
      create table rate_providers as select 1 rate_group_id,1 provider_group_id""")
    tx.match_roster(db, "BAV")
    # 1/5 qualifies. 1/6 fails even though the other five lose their role.
    assert db.execute("select npi from supported").fetchall() == [(2,)]


def test_individual_only_match_shared_by_fl_oscar_and_ambetter(db):
    db.execute("""create table registered as select npi,'1' kind,'FL' state,'12086' county,
        'Miami' city,'33101' postal,tax from (values
        ('1000000001','282N00000X 207R00000X'),
        ('1000000002','282N00000X 207T00000X')
      ) t(npi,tax);
      create table providers as select 1 provider_group_id,npi,'ein' tin_type,'12-3456789' tin from registered;
      create table identity_map as select 't123456789' org,'12086' county,'Miami' city,1 provider_id;
      create table catalog as select 1 plan_id,'12086' county,'N' network;
      create table directory as select 1 plan_id,npi,'INDIVIDUAL' kind,postal,'MIAMI' city,
          date '2026-12-01' as_of,'A' shard,'PREFERRED' tier from registered;
      create table allowed as select 'neuro' as role, prefix from (values ('282N'),('207T')) t(prefix);
      create table target as select '12086' county,1 provider_id,'neuro' as role,'64721' code,40713 cents;
      create table applicable as select 1 rate_group_id,'neuro' as role,'64721' code,
           40713 cents,date '2999-12-31' expires;
      create table rate_providers as select 1 rate_group_id,1 provider_group_id""")
    fl.match(db)
    assert db.execute("select npi from supported").fetchall() == [("1000000002",)]


def test_mask_resume_requires_matching_receipts(tmp_path):
    path = tmp_path / "registry.parquet"
    path.write_bytes(b"test fixture")
    prices = tmp_path / "prices"
    prices.mkdir()
    with pytest.raises(ValueError, match="Missing taxonomy"):
        broad.guard_masks(tmp_path)
    receipt = tmp_path / "registry-masks.json"
    receipt.write_text(
        json.dumps({"policy": broad.MASK_POLICY, "registry": broad.hashfile(path)})
    )
    completed = prices / "job"
    completed.mkdir()
    with pytest.raises(ValueError, match="Unversioned"):
        broad.guard_masks(tmp_path)
    completed.rename(tmp_path / "old")
    broad.guard_masks(tmp_path)
    completed.mkdir()
    broad.guard_masks(tmp_path)
    path.write_bytes(b"different")
    with pytest.raises(ValueError, match="Registry mask drift"):
        broad.guard_masks(tmp_path)
    receipt.write_text(
        json.dumps({"policy": broad.MASK_POLICY, "registry": broad.hashfile(path)})
    )
    with pytest.raises(ValueError, match="Price mask drift"):
        broad.guard_masks(tmp_path)
