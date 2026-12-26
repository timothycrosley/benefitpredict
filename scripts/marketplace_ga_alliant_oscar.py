"""Private Oscar GA split-ZIP research. No promotion from product to plan prices."""

import hashlib
import json
import tempfile
from pathlib import Path

import duckdb
import ijson

from scripts.marketplace_oscar_tx import settings
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

HOLD = ROOT / "reports/national-discovery/oscar-ga-rornc1nr/hold"
REG = ROOT / "staging/national-providers-20261220/registry.parquet"


class Fingerprint:
    def __init__(self, f):
        self.f = f
        self.digest = hashlib.sha256()

    def read(self, n=-1):
        data = self.f.read(n)
        self.digest.update(data)
        return data


def project(r, ids):
    if (
        r["type"] != "INDIVIDUAL"
        or not "2025-12-25" <= r["last_updated_on"] <= "2026-12-25"
    ):
        return
    tiers = {}
    for p in r["plans"]:
        key = p["plan_id"]
        if key in ids and p["plan_id_type"] == "HIOS-PLAN-ID" and 2027 in p["years"]:
            tiers.setdefault(key, set()).add(p["network_tier"])
    plans = sorted(k for k, v in tiers.items() if v == {"PREFERRED"})
    if plans:
        for a in r["addresses"]:
            if a["state"] == "GA":
                yield (
                    r["npi"],
                    r["last_updated_on"],
                    ",".join(plans),
                    a["zip"][:5],
                    a["city"].strip().upper(),
                    a["address"],
                    a.get("address_2") or "",
                    str(r["accepting"]),
                    json.dumps(r["specialty"]),
                )


def prepare(tag):
    e = json.loads((HOLD / f"{tag}-evidence.json").read_text())
    file, _, expected = e["directory"]
    cat = HOLD / f"{tag}-catalog.parquet"
    require(hashfile(cat) == e["files"][cat.name], "catalog drift")
    d = duckdb.connect(
        config={"threads": 1, "memory_limit": "130MB", "max_temp_directory_size": "0GB"}
    )
    for t in ("providers", "rates", "rate_providers"):
        path = Path(e["source"]) / (t + ".parquet")
        d.read_parquet(str(path)).create_view(t)
    d.read_parquet(str(REG)).create_view("registry")
    d.read_parquet(str(cat)).create_view("catalog")
    return d, e, file, expected


def scan(tag):
    d, e, file, expected = prepare(tag)
    q = d.execute
    ids = {k for (k,) in q("select distinct plan_id from catalog").fetchall()}
    npis = {
        k
        for (k,) in q("""select npi from registry semi join providers using(npi)
         where kind='1' and state='GA'""").fetchall()
    }
    sites = set()
    with (ROOT / "raw/parity20" / file).open("rb") as f:
        reader = Fingerprint(f)
        for r in ijson.items(reader, "item"):
            if r["npi"] in npis:
                sites.update(project(r, ids))
        require(reader.digest.hexdigest() == expected, "directory drift")
    require(bool(sites), "no usable listings")
    q(
        """create table sites as select *,case
       when county is null or county='' then 'missing'
       when zip5=postal and locality=upper(trim(city)) then 'aligned'
       else 'other_site' end registry_match
       from (select unnest(?) npi,unnest(?) as_of,unnest(?) plan_ids,unnest(?) zip5,unnest(?) locality,
          unnest(?) street,unnest(?) suite,unnest(?) accepting,unnest(?) specialty)
       join registry using(npi) where state='GA' and kind='1'""",
        [list(c) for c in zip(*sorted(sites))],
    )
    print(
        tag,
        q(
            "select registry_match,count(*),count(distinct npi) from sites group by all"
        ).fetchall(),
        flush=True,
    )
    with reservation(100_000_000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix=f"oscar-{tag}-",
                dir=data_directory(root / "reports/national-discovery"),
            )
        )
        for kind in ("missing", "aligned", "other_site"):
            d.sql(
                f"select * exclude(organization) from sites where registry_match='{kind}'"
            ).write_parquet(str(out / f"{kind}.parquet"), compression="zstd")
        (out / "evidence.json").write_text(
            json.dumps(
                dict(
                    e,
                    scope="Held product leads. INDIVIDUAL PREFERRED 2027 HIOS, exact plan IDs per record. No street or price confirmation.",
                    exports={p.name: hashfile(p) for p in out.glob("*.parquet")},
                ),
                indent=2,
            )
        )
    print(out, flush=True)
    d.close()
    return out


def terms(d, folder):
    manifest = json.loads((folder / "evidence.json").read_text())
    files = []
    for name, digest in manifest["exports"].items():
        require(hashfile(folder / name) == digest, "projection drift")
        files.append(str(folder / name))
    d.read_parquet(files).create_view("sites")
    require(
        d.execute(
            "select count(distinct plan_ids) from sites where registry_match='aligned'"
        ).fetchone()[0]
        == 1,
        "Different plan sets require per-plan conflict checks",
    )
    settings(d)
    q = d.execute
    q("""create temp table roles as
       with specialties as (select npi,unnest(string_split(tax,' ')) specialty from (select distinct npi,tax from sites))
       select distinct npi,role,code from specialties join allowed on starts_with(specialty,prefix)""")
    q("""create temp table groups_ok as
       select provider_group_id,min(replace(tin,'-','')) ein,min(business_name) business_name
       from providers group by 1 having count(distinct tin)=1 and count(distinct business_name)=1
       and bool_and(coalesce(tin_type='ein' and regexp_full_match(tin,'[0-9]{2}-?[0-9]{7}')
          and length(trim(business_name))>0,false))""")
    q("""create temp table valid as
       select distinct npi,g.*,a.* from groups_ok g join providers p using(provider_group_id)
       join rate_providers using(provider_group_id)
       join applicable a using(rate_group_id) semi join roles using(npi,role,code)
       where list_contains(string_split(service_codes,','),'11')""")
    q("""create temp table proof as
       select *,count(distinct cents) over(partition by npi,ein,role,code)=1 consistent
       from valid""")
    q("""create temp table local as
       select distinct npi,county,plan_ids,role,code,ein,cents
       from proof join sites using(npi) where consistent and registry_match='aligned'""")
    q("""create temp table units as
       with billing as (select county,plan_ids,role,code,ein from local group by all having count(distinct cents)=1),
       scoped as (select county,unnest(string_split(plan_ids,',')) plan_id,role,code,ein from billing)
       select plan_id,county,role,code,count(distinct ein) billing_ids from scoped semi join catalog using(plan_id,county)
       group by all""")
    print(
        q("""select registry_match,count(distinct npi),count(distinct npi) filter(code='99213')
       from sites join proof using(npi) where consistent group by all""").fetchall()
    )
    print(
        q("""select count(distinct (plan_id,county)),count(distinct (plan_id,county,code)),
       count(distinct (plan_id,county,code)) filter(billing_ids>=3),
       count(distinct (plan_id,county)) filter(code='99213') from units""").fetchall()
    )


def replay(tag, folder):
    d, e, *_ = prepare(tag)
    require(
        e["sha256"] == json.loads((folder / "evidence.json").read_text())["sha256"],
        "wrong shard",
    )
    terms(d, folder)
    with reservation(100_000_000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix=f"oscar-{tag}-terms-",
                dir=data_directory(root / "reports/national-discovery"),
            )
        )
        for table in ("proof", "units"):
            d.table(table).write_parquet(
                str(out / f"{table}.parquet"), compression="zstd"
            )
        (out / "evidence.json").write_text(
            json.dumps(
                {
                    "projection": str(folder),
                    "scope": "Product leads only. Join proof on NPI within this panel only. Registry matches by ZIP5 and city. Street, billing location, product-to-network unresolved.",
                    "inputs": {
                        p.name: hashfile(p) for p in Path(e["source"]).glob("*.parquet")
                    },
                    "exports": {p.name: hashfile(p) for p in out.glob("*.parquet")},
                },
                indent=2,
            )
        )
    print(out, flush=True)
    d.close()


if __name__ == "__main__":
    require(
        hashfile(REG)
        == json.loads((HOLD / "GA065-evidence.json").read_text())["registry"],
        "registry drift",
    )
    for tag in ("GA065", "GA063"):
        replay(tag, scan(tag))
