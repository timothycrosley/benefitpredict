"""Read-only Preferred Blue office overlap review. No inventory or price changes."""

import gzip
import json

import duckdb
import ijson

from scripts import marketplace_nd_office as nd
from scripts.marketplace_ga_alliant_oscar import Fingerprint
from scripts.national_release import hashfile
from scripts.national_verify import require

FOLDER = nd.ROOT / "staging/national-coverage/nd-professional-ffa4cctm"
PINS = {
    1: "59aa43ca8c1781372dbdc7c81217bab32b930f8e0fe70f5f8ccf7f562420bcda",
    2: "4f550adb6058e1ebe566ef620c158120dd839eadf47f0b32b485d0473f8445fe",
    3: "2b7671ca601113774d962a3c209ec366369b8e8017b475a3b77a27287fefd443",
    4: "f5a56eb1a64dc5249550c4d26fae037e0999ee45ddb7dbcab484111dfac4f19b",
    6: "0635c2dfc5ee5d91d9558b4e84f135b181cc457716bcf1e46b6da452859dc118",
    7: "3dbf4d9c49c92a69e1bcee983df5a83cadcbccd5d8c524582cef35a9c376f3dd",
    8: "48c499458e52e3bf64fc98c5dcdcce19c0044299b956a2a9c25e8a4e11212528",
    9: "be83396a94f8cf40575b136c38837d07f6c10bff15df042cf6ec47181b642aca",
}


def missing_part(path, digest, codes):
    # Parts 5 and 10 lack typed projections. The latter carries outpatient
    # institutional percentage terms for the same codes.
    with path.open("rb") as f:
        source = Fingerprint(f)
        with gzip.GzipFile(fileobj=source) as decoded:
            observed = 0
            excluded = 0
            for item in ijson.items(decoded, "in_network.item"):
                observed += 1
                if item["billing_code"] not in codes:
                    continue
                for rate in item["negotiated_rates"]:
                    for price in rate["negotiated_prices"]:
                        require(
                            price["billing_class"] == "institutional"
                            and price["negotiated_type"] == "percentage",
                            "Recheck additional code overlap",
                        )
                        excluded += 1
        require(source.digest.hexdigest() == digest, "Raw file changed")
        require(observed, "No input items")
    return {"items": observed, "institutional_percentage_rows": excluded}


def load(db):
    require(hashfile(FOLDER / "manifest.json") == nd.MANIFEST, "ND parent drift")
    m = json.loads((FOLDER / "manifest.json").read_bytes())
    require(
        hashfile(FOLDER / "prices.parquet") == m["prices"] and len(m["parts"]) == 10,
        "ND prices changed",
    )
    db.read_parquet(str(FOLDER / "prices.parquet")).create_view("claims")
    codes = {r[0] for r in db.execute("select distinct code from claims").fetchall()}
    paths = {}
    missing = {}
    for i, info in enumerate(m["parts"], 1):
        sha = info["sha256"]
        if i not in PINS:
            path = nd.ROOT / "archive/blobs" / sha[:2] / (sha + ".gz")
            require(
                path.stat().st_size == info["bytes"] and info["bytes"] < 25_000_000,
                "Size drift",
            )
            missing[i] = missing_part(path, sha, codes)
            continue
        p = nd.ROOT / "cache/national-coverage" / ("nd-office-" + sha)
        require(hashfile(p / "audit.json") == PINS[i], "Typed part changed")
        a = json.loads((p / "audit.json").read_bytes())
        require(
            a["inputs"][:2] == [sha, m["reader"]]
            and codes <= set(a["inputs"][2])
            and all(hashfile(p / k) == v for k, v in a["hashes"].items()),
            "Part drift",
        )
        paths[i] = p
    for name in ("rates", "providers", "rate_providers"):
        db.execute(
            "create temp table "
            + name
            + " as "
            + " union all ".join(
                f"select {i} part,* from read_parquet('{p / name}.parquet')"
                for i, p in paths.items()
            )
        )
    return missing


def check(db):
    q = db.execute
    q("""create temp table members as select distinct part,npi,provider_group_id,replace(tin,'-','') ein,business_name
 from providers where tin_type='ein' and regexp_full_match(tin,'[0-9]{2}-?[0-9]{7}')""")
    q("""create temp table keys as select distinct part,provider_group_id,npi,biller,ein,code,cents,role,pos
  from claims join members using(part,provider_group_id,npi)""")
    q("""create temp table terms as select part,provider_group_id,rate_group_id,billing_code code,negotiated_rate amount,service_codes,expiration_date,setting
  from rates join rate_providers using(part,rate_group_id) where billing_class='professional' and billing_code_type='CPT' and modifiers='' and negotiation_arrangement='ffs' and negotiated_type='negotiated' and setting in ('outpatient','both') and try_cast(expiration_date as date)>=date '2027-01-01' and (list_contains(string_split(service_codes,','),'11') or coalesce(service_codes,'') in ('','00','CSTM-00'))""")
    q(
        """create temp table offers as select distinct part,provider_group_id,rate_group_id,code,amount,service_codes,expiration_date,setting,npi,ein from terms join members using(part,provider_group_id)"""
    )
    q("""create temp table alternatives as select distinct k.*,o.part other_part,o.provider_group_id other_group,o.rate_group_id,o.npi other_npi,o.ein other_ein,amount,service_codes,expiration_date,setting
  from keys k join offers o on k.code=o.code and k.npi=o.npi
  union select distinct k.*,o.part,o.provider_group_id,o.rate_group_id,o.npi,o.ein,amount,service_codes,expiration_date,setting from keys k join offers o on k.code=o.code and k.ein=o.ein""")

    q(
        """create temp table different as from alternatives where not coalesce(isfinite(amount) and abs(amount*100-cents)<0.000001,false)"""
    )


def summary(db):
    q = db.execute
    require(
        q(
            "select count(*),count(distinct(plan_id,county,code)),count(distinct(plan_id,county)),count(distinct part) from claims"
        ).fetchall()
        == [(3376, 564, 174, 7)],
        "ND population drift",
    )
    require(
        not q(
            """from claims c anti join alternatives a on c.npi=a.npi and c.part=a.part and c.provider_group_id=a.provider_group_id and c.code=a.code and c.cents=a.cents and c.pos=a.service_codes and c.part=a.other_part and c.provider_group_id=a.other_group and a.npi=a.other_npi and c.expiry=a.expiration_date and c.setting=a.setting and abs(a.amount*100-c.cents)<1e-6 limit 1"""
        ).fetchall(),
        "Missing original",
    )
    require(
        not q(
            "from (select biller from keys group by biller having count(distinct ein)>1 union all select ein from keys group by ein having count(distinct biller)>1)"
        ).fetchall(),
        "Nonunique EIN",
    )
    q("create temp table specialties(role varchar,prefix varchar)")
    db.executemany(
        "insert into specialties values(?,?)",
        [
            (r, pre)
            for (r,) in q("select distinct role from claims").fetchall()
            for pre in nd.ROLES[r]
        ],
    )
    q(
        """create temp table cases as select distinct c.*,a.other_npi,a.other_part,a.other_group,a.amount,a.ein=a.other_ein same_biller,
  coalesce(c.county=r.county,false) same_county,
  coalesce(c.county=r.county and c.postal=r.postal and upper(trim(r.city))=c.city,false) same_city_zip,
  coalesce(r.kind='1' and exists(select 1 from unnest(string_split(r.tax,' ')) t(taxonomy) join specialties s on starts_with(taxonomy,s.prefix) where s.role=c.role),false) aligned
 from claims c join different a using(part,provider_group_id,npi,biller,code,cents,role,pos)
 left join (from read_parquet(?) where state='ND') r on r.npi=a.other_npi""",
        [str(nd.REG / "registry.parquet")],
    )
    out = {}
    for name, clause in [
        ("same_npi", "npi=other_npi"),
        ("same_ein", "same_biller"),
        ("same_county", "same_biller and same_county"),
        ("same_city_zip", "same_biller and same_city_zip"),
        ("same_role_city_zip", "same_biller and same_city_zip and aligned"),
    ]:
        row = q(f"""with flags as (from claims semi join (from cases where {clause}) using(part,provider_group_id,npi,biller,code,cents,role,pos,county,plan_id))
   select count(*) links,count(distinct(plan_id,county,code)) units,count(distinct(plan_id,county)) listings,count(distinct npi) npis,count(distinct biller) billers from flags""")
        out[name] = dict(zip([r[0] for r in row.description], row.fetchall()[0]))
    out["displayed_conflicts"] = q(
        """select count(*) from (select plan_id,county,provider,city,code,role from claims group by all having count(distinct cents)>1)"""
    ).fetchall()[0][0]
    out["comparable_three"] = q(
        """select count(*) from (select distinct plan_id,county,code from (select plan_id,county,code,role from claims group by all having count(distinct biller)>=3))"""
    ).fetchall()[0][0]
    return out


def audit():
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "450MB",
            "max_temp_directory_size": "0GB",
            "temp_directory": "",
        }
    ) as db:
        skipped = load(db)
        check(db)
        return {"uncached_part_counts": skipped, **summary(db)}


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True))
