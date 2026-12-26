"""Offline Oscar competition audit. Export a strict subset of private Oscar evidence."""

import hashlib
import json
import tempfile
from pathlib import Path

import duckdb

from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

BASE = ROOT / "staging/national-coverage/participation-3r17ayzc"
PIN = "c0819562893546a783aeff0f106a0601162a0a9dea648d1da310179826eb3150"
PANELS = {
    "HMO": (
        "oscar-tx-ip57u_vc",
        "e16e8f7ac166ccff0bebfc4ccccced5e94a95f79ca88e86f2be71c3388caf2a7",
        "91bd080950b2e70a4acc84dbfcfce4329eca73f473265518e7664735c55f612c",
    ),
    "EPO": (
        "oscar-tx-ip57u_vc",
        "2289fa79b7da84ce2fd418cd2d699699b93f0e768e219cf9fecfacccf0111439",
        "de439e2ac7843b7faed7f85bb178e97d6ecbe219ab17fd3e4c2329454ea4f2c0",
    ),
    "VA": (
        "oscar-va-a8k88dk0",
        "baf95c39ec2b8358374bc9a2d8a8f9d8bf37ff1cee564bda9ee5b8f7c31fbefe",
        "c65b9056526c0d02a4575e07a60a5c96d0518651cad924a46f53ade0bb395930",
    ),
    "Choice": (
        "oscar-il-choice-5p5aofrv",
        "e98e67763c2f620dd975bd721f548d445237e81898427f3f2abe965c6cf7f1ba",
        "7c500072431b76170ca45a7dadd32898f5ec8bb040fef4a1af9e726eb74e813f",
    ),
    "Select": (
        "oscar-il-select-r02towpg",
        "035e6b6f4839e3c3a44877c489604db862a8ea855d922025840f23aeae1333dc",
        "aac8bed0f865c6deedce5f891a47266937954781dda07e6f27ab2a55df949049",
    ),
}


def checked(path, pin):
    require(path.stat().st_size < 10_000_000, "Unexpected input size")
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == pin, f"Drift in {path.name}")
    return raw


def load(d, table, path, pin):
    checked(path, pin)
    d.execute(
        f"create or replace temp table {table} as from read_parquet(?)", [str(path)]
    )


def screen(d):
    q = d.execute
    q("""create or replace temp table typed as
        select distinct provider_group_id,npi,replace(tin,'-','') ein
        from providers semi join evidence using(npi)
        where tin_type='ein' and regexp_full_match(tin,'[0-9]{2}-?[0-9]{7}')""")
    q("""create or replace temp table needed as
        select distinct npi,provider_group_id,rate_group_id,code,cents,service_codes,expires
        from evidence""")
    # Include all other groups for this NPI and billing organization, including
    # terms that were not singleton groups or selected in the compact files.
    q("""create or replace temp table offers as
        select distinct npi,ein,provider_group_id,rate_group_id,billing_code code,
          negotiated_rate,service_codes,expiration_date::date expires,setting
        from typed join rate_providers using(provider_group_id)
        join rates using(rate_group_id)
        where billing_class='professional' and negotiated_type='negotiated'
          and negotiation_arrangement='ffs' and setting in ('both','outpatient')
          and modifiers='' and billing_code_type in ('HCPCS','CPT')
          and expiration_date::date>=date '2027-01-01'""")
    q("""create or replace temp table decisions as
        select n.*,min(t.ein) ein,count(distinct t.ein)=1
          and bool_or(o.provider_group_id=n.provider_group_id and o.rate_group_id=n.rate_group_id
             and o.expires=n.expires and o.service_codes=n.service_codes and o.setting='both')
          and bool_and(coalesce(o.negotiated_rate>0 and
             abs(o.negotiated_rate*100-n.cents)<0.000001,false)) agrees
        from needed n join typed t using(npi,provider_group_id)
        join offers o using(npi,ein,code)
        where n.service_codes='CSTM-00' or o.service_codes='CSTM-00'
          or list_has_any(string_split(n.service_codes,','),string_split(o.service_codes,','))
        group by all""")
    q("""create or replace temp table reviewed as
        from evidence left join decisions using(npi,provider_group_id,rate_group_id,code,cents,service_codes,expires)""")
    return q("select count(*), countif(agrees is not true) from reviewed").fetchall()[0]


def panel(d, name, info):
    folder, pin, normalized = info
    path = ROOT / "reports/national-discovery" / folder
    tx = name in ("HMO", "EPO")
    prefix = name + "-" if tx else ""
    meta = json.loads(checked(path / (prefix + "evidence.json"), pin))
    src = Path(meta["source"])
    proof = json.loads(checked(src / "evidence.json", normalized))
    require(proof["inputs"]["digest"] == meta["sha256"] == src.name, "Wrong source")
    for table in ("providers", "rates", "rate_providers"):
        file = table + ".parquet"
        load(d, table, src / file, proof["hashes"][file])
    file = prefix + "supported.parquet" if tx else "evidence.parquet"
    load(d, "evidence", path / file, meta["files"][file])
    before, rejected = screen(d)
    stats = {"sha256": src.name, "witnesses": before, "disputed": rejected}
    if tx:
        load(
            d,
            "billing",
            Path(meta["stage"]) / "providers.parquet",
            meta["candidate"]["providers.parquet"],
        )
        state, network, product = "TX", meta["network"], meta["product"]
    else:
        load(
            d,
            "billing",
            path / "identity_map.parquet",
            meta["files"]["identity_map.parquet"],
        )
        state = meta["state"]
        product = "25922VA" if state == "VA" else "11574IL"
        network = product[:5] + ":" + meta["network"] + ":2027"
    # If a display key can refer to multiple billing identities or
    # incompatible amounts, withhold the whole key, across all plans.
    d.execute("""create or replace temp table screened as
        select distinct county,plan_id,provider,b.city,code,role,cents,service_codes,
          expires expiration_date,as_of::date directory_date,
          bool_and(coalesce(agrees,false)) over w
          and count(distinct ein) over w=1 and count(distinct cents) over w=1 safe
        from reviewed join billing b using(county,provider_id)
        window w as (partition by county,provider,b.city,code,role)""")
    d.execute(
        """insert into eligible
        from original semi join (from screened where safe)
        using(county,plan_id,provider,city,code,role,cents,service_codes,expiration_date,directory_date)
        where source_sha=? and network=? and starts_with(plan_id,?) and state=? and year=2027
          and snapshot='2026-12-01' and billing_class='professional' and basis='negotiated'
          and setting='both' and modifier='' and disclosure_level='product'""",
        [src.name, network, product, state],
    )
    return stats


def counts(d, table):
    return d.execute(f"""select count(*),count(distinct(plan_id,county,code)),
        count(distinct(plan_id,county)) from {table}""").fetchall()[0]


def run():
    meta = json.loads(checked(BASE / "manifest.json", PIN))
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "850MB", "temp_directory": ""}
    ) as d:
        report = {}
        for st, issuer, names in [
            ("VA", "25922VA", ["VA"]),
            ("IL", "11574IL", ["Choice", "Select"]),
            ("TX", "20069TX", ["HMO", "EPO"]),
        ]:
            pin = meta["states"][st]["sha256"]
            path = BASE / st / "participation.parquet"
            checked(path, pin)
            d.execute(
                "create or replace temp table original as from read_parquet(?) where starts_with(plan_id,?)",
                [str(path), issuer],
            )
            d.execute("create or replace temp table eligible as from original limit 0")
            result = {name: panel(d, name, PANELS[name]) for name in names}
            record = {
                "input_sha256": pin,
                "panels": result,
                "measures": ["rows", "plan_county_codes", "pairs"],
                "before": counts(d, "original"),
                "after": counts(d, "eligible"),
            }
            print(st, record, flush=True)
            require(0 < record["after"][0] <= record["before"][0], "Unexpected subset")
            for table in (
                "offers",
                "providers",
                "rate_providers",
                "rates",
                "typed",
                "billing",
                "evidence",
                "needed",
                "decisions",
                "screened",
                "reviewed",
            ):
                d.execute(f"drop table {table}")
            d.execute(f"create temp table {st}_rejected as from original limit 0")
            for (plan,) in d.execute(
                "select distinct plan_id from original"
            ).fetchall():
                require(
                    not d.execute(
                        "from eligible where plan_id=? except all from original where plan_id=? limit 1",
                        [plan, plan],
                    ).fetchall(),
                    "Added evidence",
                )
                d.execute(
                    f"insert into {st}_rejected from original where plan_id=? except all from eligible where plan_id=?",
                    [plan, plan],
                )
            d.execute("drop table original")
            d.execute(f"alter table eligible rename to {st}_participation")
            record["rejected"] = counts(d, st + "_rejected")
            report[st] = record
        with reservation(30_000_000) as root:
            out = Path(
                tempfile.mkdtemp(
                    prefix="oscar-overlap-",
                    dir=data_directory(root / "reports/national-discovery"),
                )
            )
            for st, record in report.items():
                for kind in ("participation", "rejected"):
                    table = st + "_" + kind
                    dest = data_directory(out / st) / (kind + ".parquet")
                    d.execute(
                        f"copy {table} to '{dest}' (format parquet, compression zstd)"
                    ).fetchall()
                    d.read_parquet(str(dest)).create_view("written", replace=True)
                    require(
                        d.table("written").columns == d.table(table).columns
                        and d.table("written").types == d.table(table).types
                        and counts(d, "written") == counts(d, table)
                        and all(
                            not d.execute(
                                f"from written where plan_id=? except all from {table} where plan_id=? limit 1",
                                [plan, plan],
                            ).fetchall()
                            for (plan,) in d.execute(
                                "select distinct plan_id from written"
                            ).fetchall()
                        ),
                        "Invalid export",
                    )
                    record[kind + "_sha256"] = hashlib.sha256(
                        dest.read_bytes()
                    ).hexdigest()
            (out / "manifest.json").write_text(json.dumps(report, indent=2))
            print(out, report)


if __name__ == "__main__":
    run()
