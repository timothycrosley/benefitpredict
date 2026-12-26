"""Broader professional fee comparisons, preserving all scoped observations."""

import json
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_ambetter_ky_expand import panel_label
from scripts.marketplace_observations import EVIDENCE, PIN
from scripts.marketplace_pos_overlay import checked
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation


def analyze(d, tag, r):
    e = r["evidence"]
    src = Path(checked(Path(e["folder"]) / "evidence.json", e["sha256"])["source"])
    proof = json.loads((src / "evidence.json").read_bytes())
    require(proof["inputs"]["digest"] == r["digest"], "Disclosure mismatch")
    for name in ("providers", "rates", "rate_providers", "groups"):
        path = src / (name + (".json" if name == "groups" else ".parquet"))
        require(hashfile(path) == proof["hashes"][path.name], "Source drift")
        if name == "groups":
            label = panel_label(tag.removesuffix("-sites").removesuffix("-dac"))
            groups = [
                int(k) for k, v in json.loads(path.read_bytes()).items() if label in v
            ]
            require(groups, "Missing panel")
            d.execute(
                "create or replace temp table labels as select unnest(?::bigint[]) provider_group_id",
                [groups],
            )
        else:
            d.execute(
                f"create or replace temp table {name} as from read_parquet(?)",
                [str(path)],
            )
    d.execute(
        """create or replace temp table scoped as
       select distinct source_sha,network,npi,org,code,service_codes,cents from recovered
       where network=? and source_sha=?""",
        [r["network"], r["digest"]],
    )
    d.execute("""create or replace temp table pool as
       with p as (select distinct provider_group_id,npi,'t'||replace(tin,'-','') org
           from providers semi join labels using(provider_group_id)
           where tin_type='ein' and (npi in (select npi from scoped)
               or 't'||replace(tin,'-','') in (select org from scoped)))
       select distinct p.npi,p.org,billing_code code,negotiated_rate,service_codes,
         try_strptime(expiration_date,['%m/%d/%Y','%Y-%m-%d']) expires
       from p join rate_providers using(provider_group_id) join rates using(rate_group_id)
       where billing_code in (select code from scoped) and billing_class='professional'
         and modifiers='' and negotiated_type='negotiated' and negotiation_arrangement='ffs'
         and setting in ('both','outpatient') and billing_code_type in ('HCPCS','CPT')""")
    d.execute("""insert into broad
      with matches as (
         select s.*,p.npi peer_npi,p.org peer_org,p.negotiated_rate,p.expires,p.service_codes peer_pos
         from scoped s join pool p on p.code=s.code and p.npi=s.npi
         union all
         select s.*,p.npi,p.org,p.negotiated_rate,p.expires,p.service_codes
         from scoped s join pool p on p.code=s.code and p.org=s.org and p.npi<>s.npi
      ), terms as (
         select *,abs(negotiated_rate*100-cents)>0.000001 differs,
           expires is null or coalesce(peer_pos,'') in ('','00','CSTM-00') or negotiated_rate is null or negotiated_rate<=0 uncertain
         from matches where (expires is null or expires>=date '2027-01-01') and
           (list_contains(string_split(peer_pos,','),service_codes) or coalesce(peer_pos,'') in ('','00','CSTM-00'))
      )
      select source_sha,network,npi,org,code,service_codes,cents,
        bool_or(uncertain) unknown_terms,
        bool_or(peer_org<>org) alternate_biller,
        bool_or(peer_org<>org and differs) alternate_amount,
        bool_or(peer_npi<>npi and differs) peer_amount,
        bool_or(peer_npi=npi and peer_org=org and differs) exact_conflict
      from terms group by all""")


def main():
    proof = checked(EVIDENCE / "report.json", PIN)
    path = EVIDENCE / "recovered.parquet"
    require(hashfile(path) == proof["proof"][path.name], "Changed recovery")
    with (
        reservation(10000000),
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "700MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d,
    ):
        d.read_parquet(str(path)).create_view("recovered")
        d.execute("""create temp table broad as select source_sha,network,npi,org,code,service_codes,cents,
         false as unknown_terms,false as alternate_biller,false as alternate_amount,false as peer_amount,false as exact_conflict from recovered limit 0""")
        for tag, row in proof["panels"].items():
            if proof["waterfall"][tag]["raw_sample"].get("recovered_unique"):
                analyze(d, tag, row)
        d.execute(
            """create view wider as select * from recovered join broad using(source_sha,network,npi,org,code,service_codes,cents)"""
        )
        require(
            d.execute("select count(*),countif(exact_conflict) from broad").fetchone()
            == (125, 0)
            and d.execute("select count(*) from wider").fetchone() == (2056,),
            "Broader scope drift",
        )
        out = Path(
            tempfile.mkdtemp(prefix="price-peers-", dir=data_directory(EVIDENCE.parent))
        )
        dst = out / "scoped.parquet"
        d.execute("copy wider to ? (format parquet,compression zstd)", [str(dst)])
        counts = {}
        for table in ("broad", "wider"):
            cur = d.execute(
                f"""select unknown_terms,alternate_biller,alternate_amount,peer_amount,count(*) n from {table} group by all order by all"""
            )
            counts[table] = [
                dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()
            ]
        (out / "report.json").write_text(
            json.dumps(
                {
                    "private": True,
                    "parent": PIN,
                    "sha": hashfile(dst),
                    "counts": counts,
                    "scope": "Distinct clinician and biller schedules. Peer signals describe alternatives. No patient or site price claims.",
                },
                indent=2,
            )
        )
        print(out, counts)


if __name__ == "__main__":
    main()
