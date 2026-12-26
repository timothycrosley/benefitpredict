"""One-plan AZ018 replay for the exact accent-only title exception. Private only."""

import argparse
import hashlib
import json
import tempfile
from pathlib import Path

import duckdb
import ijson

from scripts import marketplace_oscar_tx as tx
from scripts.marketplace_oscar_overlap import checked, load
from scripts.marketplace_oscar_residual import PINS
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

TAG = "AZ018"
PID = "13877AZ0070086"
NET = "049d7657937232bfbfe7"
NAME = "Buena Salud Bronce Simple Para Diabetes con Dental + Vision para Adultos"
AREAS = {"04013", "04019", "04021", "04023"}
META = ROOT / "reports/national-discovery/oscar-az-kyyh8acg"
OUT = ROOT / "reports/national-coordination/integration"
CONFIG = {
    "threads": 1,
    "memory_limit": "245MB",
    "max_temp_directory_size": "0GB",
    "preserve_insertion_order": False,
}


def metadata(d):
    m = json.loads(checked(META / "AZ018-evidence.json", PINS[TAG][0]))
    require(
        m["products"] == [PID[:10]]
        and m["network"] == NET
        and m["group"] == "accepted"
        and not m["hold"]
        and m["plan_file"] == tx.PLAN_HASH,
        "Unexpected product scope",
    )
    load(
        d, "plans", Path(m["stage"]) / "plans.parquet", m["candidate"]["plans.parquet"]
    )
    rows = d.execute(
        """select county,network,name,network_name,evidence from plans where year=2027 and plan_id=?""",
        [PID],
    ).fetchall()
    require(
        len(rows) == 4
        and set(rows)
        == {(c, NET, NAME, "Individual Arizona", "network-name match") for c in AREAS},
        "Catalog drift",
    )
    data = json.loads(checked(tx.PLANS, tx.PLAN_HASH))
    names = tx.plans(data, PID[:10])
    summary = "https://www.hioscar.com/hx/sbc?state=az&year=2027&hios=" + PID + "-01"
    require(
        names[PID] == NAME.replace("Vision", "Visión")
        and [
            r["summary_url"] for r in data if r["plan_id"] == PID and 2027 in r["years"]
        ]
        == [summary],
        "Issuer title or HIOS drift",
    )
    require(
        [k for k, v in names.items() if v.replace("Visión", "Vision") == NAME] == [PID],
        "Ambiguous plan name",
    )
    for name in ("listed", "supported"):
        f = TAG + "-" + name + ".parquet"
        load(d, name, META / f, m["files"][f])
        require(
            not d.execute(f"from {name} where plan_id=? limit 1", [PID]).fetchall(),
            "Existing directory match",
        )
    return m, {
        "plan": PID,
        "year": 2027,
        "network": NET,
        "issuer_title": names[PID],
        "catalog_title": NAME,
        "summary": summary,
        "issuer_plan_hash": tx.PLAN_HASH,
        "source": m["sha256"],
        "meta": PINS[TAG][0],
    }


class Reader:
    def __init__(self, stream):
        self.stream = stream
        self.sha = hashlib.sha256()

    def read(self, n):
        b = self.stream.read(n)
        self.sha.update(b)
        return b


def project(d, m, proof):
    shard, _, digest = m["directory"]
    f = tx.RAW / shard
    require(
        f.stat().st_size == 870648694 and shard == "provider-30179343fa87674f",
        "Unexpected directory",
    )
    wanted = {r[0] for r in d.execute("select distinct npi from supported").fetchall()}
    rows = []
    seen = 0
    with f.open("rb") as stream:
        reader = Reader(stream)
        for pos, item in enumerate(ijson.items(reader, "item"), 1):
            seen = pos
            if item["npi"] not in wanted or item["type"] != "INDIVIDUAL":
                continue
            for p in item["plans"]:
                if p["plan_id"] != PID or 2027 not in p["years"]:
                    continue
                require(
                    p["plan_id_type"] == "HIOS-PLAN-ID"
                    and p["network_tier"] == "PREFERRED",
                    "Unexpected target tier",
                )
                for a in item["addresses"]:
                    if (
                        a["state"] == "AZ"
                        and "2025-12-25" <= item["last_updated_on"] <= "2026-12-25"
                    ):
                        rows.append(
                            (
                                pos,
                                item["npi"],
                                a["zip"][:5],
                                a["city"].strip().upper(),
                                item["last_updated_on"],
                            )
                        )
        require(
            not reader.read(1) and reader.sha.hexdigest() == digest, "Directory drift"
        )
    require(rows and len(rows) < 100000, "Unexpected projection")
    dest = Path(tempfile.mkdtemp(prefix="az018-proof-", dir=data_directory(OUT)))
    dest.joinpath("rows.json").write_text(json.dumps(rows, separators=(",", ":")))
    proof.update(
        shard=shard,
        digest=digest,
        scanned=seen,
        targets=len(wanted),
        rows=len(rows),
        row_sha=hashfile(dest / "rows.json"),
        private=True,
        credit=0,
    )
    dest.joinpath("proof.json").write_text(json.dumps(proof, indent=2) + "\n")
    print(dest, hashfile(dest / "proof.json"), seen, len(wanted), len(rows), flush=True)


CACHE = OUT / "az018-proof-2sbt5m4q"
PIN = "5529ec1af1fdc621212d4f59387ebb5241021ef22194b4dabc26076d2039c022"


def replay(d, m, proof):
    from scripts.marketplace_oscar_overlap import screen
    from scripts.marketplace_service_index import load as rows_table

    raw = json.loads(checked(CACHE / "proof.json", PIN))
    require(
        all(raw[k] == v for k, v in proof.items())
        and (raw["shard"], raw["digest"]) == (m["directory"][0], m["directory"][2]),
        "Projection drift",
    )
    rows = json.loads(checked(CACHE / "rows.json", raw["row_sha"]))
    rows_table(d, "target", "line npi postal city day", rows)
    root = Path(m["source"])
    norm = json.loads(checked(root / "evidence.json", PINS[TAG][1]))
    require(norm["inputs"]["digest"] == m["sha256"] == root.name, "Disclosure drift")
    for table in ["providers", "rates", "rate_providers"]:
        f = table + ".parquet"
        load(d, table, root / f, norm["hashes"][f])
    load(d, "billing", Path(m["identity_path"]), m["identity"])
    compact = Path(m["stage"]) / "prices.parquet"
    checked(compact, m["candidate"]["prices.parquet"])
    d.read_parquet(str(compact)).create_view("compact")
    q = d.execute
    tx.settings(d)
    q(
        """create temp table evidence as
      with addr as (
        select npi,postal,city,max(day::date) as_of,min(line::int) source_line from target group by all having count(distinct day)=1
      )
      select distinct s.* exclude(plan_id,as_of,shard),? plan_id,a.as_of,a.source_line
      from supported s join addr a using(npi,postal,city)
      semi join (from plans where year=2027 and plan_id=?) using(county)
      semi join applicable using(rate_group_id,code,role,cents,service_codes,setting,expires,billing_class,modifiers,negotiation_arrangement,negotiated_type)
      semi join (select county,provider_id,role,code,cents[1] cents from compact
        where network=? and scope='single network' and basis='negotiated' and modifier=''
        and len(cents)=1 and sources=[?] and snapshot=date '2026-12-01') using(county,provider_id,role,code,cents)""",
        [PID, PID, NET, m["sha256"]],
    )
    original, disputed = screen(d)
    # Require unique rate and biller even across other billing groups
    # and other clinicians at the same biller for each overlapping POS.
    q("""create temp table all_terms as
       select distinct p.npi,replace(p.tin,'-','') ein,p.tin_type,r.billing_code code,
            r.negotiated_rate,r.service_codes
       from providers p join rate_providers l using(provider_group_id)
       join rates r using(rate_group_id)
       where r.billing_class='professional' and r.negotiated_type='negotiated'
         and r.negotiation_arrangement='ffs' and r.setting in ('both','outpatient')
         and r.modifiers='' and r.billing_code_type in ('HCPCS','CPT')
         and r.expiration_date::date>=date '2027-01-01'""")
    q("""create temp table checked_bills as
       with keys as (select distinct npi,ein,code,cents,service_codes from reviewed),
       competitors as (
         select k.*,p.tin_type,p.ein other_bill,p.service_codes other_places,p.negotiated_rate
         from keys k join all_terms p using(npi,code)
         union all
         select k.*,p.tin_type,p.ein,p.service_codes,p.negotiated_rate
         from keys k join all_terms p using(ein,code)
       )
       select npi,ein,code,cents,service_codes,bool_and(coalesce(tin_type='ein' and ein=other_bill
                and negotiated_rate>0 and abs(negotiated_rate*100-cents)<0.000001,false)) consistent
       from competitors where other_places='CSTM-00' or service_codes='CSTM-00'
          or list_has_any(string_split(service_codes,','),string_split(other_places,','))
       group by all""")

    q("""create temp table witness as
       select r.*,b.provider,b.city billing_city,
          bool_and(coalesce(agrees and org='t'||ein and cents>0 and regexp_full_match(ein,'[0-9]{9}')
                and ein<>'000000000',false)) over w
          and count(distinct ein) over w=1 and count(distinct cents) over w=1 safe,
          bool_and(coalesce(consistent,false)) over w strict_ok
       from reviewed r join billing b using(county,provider_id)
       left join checked_bills using(npi,ein,code,cents,service_codes)
       window w as (partition by county,provider,b.city,code,role)""")
    require(
        q("select count(*) from witness").fetchall() == [(original,)],
        "Billing alias mismatch",
    )

    def counts(where):
        return q(f"""select county,count(*),count(distinct npi),count(distinct ein),count(distinct code),
             count(distinct code) filter(code in ('99213','99203'))
             from witness where {where} group by all order by county""").fetchall()

    proof.update(
        projection=PIN,
        counts_columns=[
            "county",
            "witnesses",
            "npi",
            "billing",
            "codes",
            "99213_or_99203",
        ],
        conflicts=disputed,
        before=counts("true"),
        residual=counts("safe"),
        conservative=counts("safe and strict_ok"),
        explicit=counts("safe and strict_ok and service_codes<>'CSTM-00'"),
        limits="Only retained registry specialty and location witnesses. Exact HIOS reprojected at city+ZIP level. No specific facility, independent ownership, patient costs, direct plan disclosure or prospective prices. CSTM-00 not proof of place.",
    )
    out = Path(tempfile.mkdtemp(prefix="az018-reviewed-", dir=data_directory(OUT)))
    q(
        """copy (select * exclude(ein) from witness order by county,code,provider_id,npi,rate_group_id,provider_group_id)
         to ? (format parquet,compression zstd)""",
        [str(out / "witness.parquet")],
    )
    proof.update(credit=0, private=True, sha256=hashfile(out / "witness.parquet"))
    (out / "proof.json").write_text(json.dumps(proof, indent=2) + chr(10))
    print(out, hashfile(out / "proof.json"))
    print(proof["before"], proof["residual"], proof["conservative"], proof["explicit"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", action="store_true")
    with reservation(12000000), duckdb.connect(config=CONFIG) as d:
        m, proof = metadata(d)
        if parser.parse_args().project:
            project(d, m, proof)
        else:
            replay(d, m, proof)
