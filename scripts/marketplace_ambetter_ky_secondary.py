"""Check previously unserved offerings against publicly listed secondary practice addresses."""

import csv
import io
import json
import shutil
import tempfile
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.broad_release import scanner
from scripts.broad_roster import ROLES
from scripts.marketplace_ambetter_ky_expand import SHARED, network_match
from scripts.marketplace_ambetter_ky_rates import SOURCES, cache
from scripts.marketplace_bcbstx_rates import codes
from scripts.marketplace_bcbstx_verify import terms
from scripts.marketplace_extensions import validate_files
from scripts.marketplace_floridablue_verify import match
from scripts.national_prices import BASE
from scripts.national_registry import REG
from scripts.national_release import hashfile, screen_practices
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

PRIOR = ROOT / "staging/national-coverage/participation-dbd127cq"
PRIOR_HASH = "d3cf8f37da1ae20b9958006a65e20f5bfb33705a947678c48a179080c2196fb3"
DIR = ROOT / "reports/national-discovery/ambetter-directory-dcj47l_y"
RAW = ROOT / "raw/parity20"
NPPES = RAW / "NPPES_Data_Dissemination_December_2026_V2.zip"
ARCHIVE_SHA = "91968ae618cc08fef1eea70dbdb185d6d3ead65441d1ebc4c18feec334e9abae"
ZIP_SHA = "3ed41278d637dc249e0323306f68be8a6c234e3090f4de88ef328dee71aeaaaf"
STATES = {"AR": "05", "LA": "22", "MO": "29", "TX": "48"}
CONFIG = {"threads": 1, "memory_limit": "1100MB", "max_temp_directory_size": "0GB"}


def norm(value):
    return " ".join(value.upper().split())


def addresses():
    require(
        hashfile(PRIOR / "manifest.json") == PRIOR_HASH
        and hashfile(DIR / "evidence.json") == SHARED,
        "Review drift",
    )
    validate_files(DIR, json.loads((DIR / "evidence.json").read_bytes())["files"])
    require(
        hashfile(NPPES) == ARCHIVE_SHA and hashfile(RAW / "zipcounty") == ZIP_SHA,
        "NPPES or county drift",
    )
    county = defaultdict(set)
    with (RAW / "zipcounty").open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f, delimiter="|"):
            county[r["GEOID_ZCTA5_20"]].add(r["GEOID_COUNTY_20"])
    with duckdb.connect(config=CONFIG) as d:
        sites = {
            (n, st, c, z, norm(street), norm(suite))
            for n, st, c, z, street, suite in d.execute(
                "select distinct npi,state,city,postal,street,suite from read_parquet(?) where state in (from unnest(?))",
                [str(DIR / "addresses.parquet"), list(STATES)],
            ).fetchall()
        }
    result = defaultdict(set)
    with (
        ZipFile(NPPES) as f,
        io.TextIOWrapper(
            f.open("pl_pfile_20050523-20261213.csv"), encoding="utf-8-sig", newline=""
        ) as stream,
    ):
        reader = csv.reader(stream)
        header = next(reader)
        require(
            header[0] == "NPI"
            and "Secondary Practice" in header[1]
            and "Postal Code" in header[5],
            "Address schema",
        )
        for r in reader:
            if r[4] not in STATES:
                continue
            key = (r[0], r[4], norm(r[3]), r[5][:5], norm(r[1]), norm(r[2]))
            if key in sites and len(county[key[3]]) == 1:
                fips = next(iter(county[key[3]]))
                if fips.startswith(STATES[r[4]]):
                    result[r[4]].add((*key, fips))
    return result


def review(d, state, sites, primary, reg_hash):
    details = json.loads((primary / "evidence.json").read_bytes())
    _, day, sha, practice_hash, _ = SOURCES[state]
    practice = BASE / state / (sha + ".parquet")
    require(
        details["sha256"] == sha
        and details["registry"] == reg_hash
        and hashfile(practice) == practice_hash,
        "Price scope",
    )
    validate_files(primary, details["files"])
    source = cache(state)
    q = d.execute
    for table in ["catalog", "identity_map", "evidence", "units"]:
        d.read_parquet(primary / (table + ".parquet")).create_view("old_" + table)
    q(
        """create temp table secondary as select unnest(?) npi,unnest(?) state,unnest(?) city,unnest(?) postal,unnest(?) street,unnest(?) suite,unnest(?) county""",
        list(map(list, zip(*sites, strict=True))),
    )
    q(
        """create temp table active as select s.*,r.tax,r.kind from secondary s join read_parquet(?) r using(npi)
    where r.kind='1' and (s.county is distinct from r.county or s.postal!=r.postal or s.city!=upper(trim(r.city)))""",
        [str(REG / "registry.parquet")],
    )
    q(
        "create temp table catalog as from old_catalog anti join old_evidence using(plan_id,county)"
    )
    q(
        """create temp table local as select distinct x.*,a.as_of,a.shard,m.plan_id,a.accepting from active x join read_parquet(?) a using(npi,state,city,postal)
         join read_parquet(?) m using(plan_set) semi join catalog using(plan_id,county)
         where upper(regexp_replace(trim(a.street),' +',' ','g'))=x.street and upper(regexp_replace(trim(a.suite),' +',' ','g'))=x.suite
         and a.as_of=date '2026-12-11'
         qualify count(distinct (x.street,x.suite)) over(partition by npi,postal,city,county,plan_id)=1""",
        [str(DIR / "addresses.parquet"), str(DIR / "memberships.parquet")],
    )
    q(
        "create temp view directory as select npi,city,postal,as_of,shard,plan_id,'INDIVIDUAL' kind,'PREFERRED' tier from local"
    )
    q(
        "create temp view registered as select distinct npi,state,city,postal,county,kind,tax from local"
    )
    q("create temp view plans as select distinct county,network from old_catalog")
    q(
        "create temp table files as select ? as network,? as digest,?::date as snapshot,'provider scope unverified' as scope",
        [details["network"], sha, day],
    )
    q(
        "create temp table raw as select *,? digest from read_parquet(?)",
        [sha, str(practice)],
    )
    screen_practices(d, state, scanner())
    q("alter table providers rename to identity_map")
    require(
        not q(
            "(from identity_map except all from old_identity_map) union all (from old_identity_map except all from identity_map) limit 1"
        ).fetchall(),
        "Provider ID mismatch",
    )
    q(
        """create temp table target as select county,provider_id,role,code,cents from screened join identity_map using(county,org)
         where basis='negotiated' and modifier='' and code in (from unnest(?))
         qualify count(distinct cents) over(partition by county,provider_id,role,code)=1""",
        [codes()],
    )
    panels = [
        (int(k), labels)
        for k, labels in json.loads((source / "groups.json").read_bytes()).items()
        if network_match(state, labels)
    ]
    q(
        "create temp table panels as select unnest(?) provider_group_id,unnest(?) network_labels",
        list(map(list, zip(*panels, strict=True))),
    )
    q(
        "create temp table providers as from read_parquet(?) semi join panels using(provider_group_id) semi join registered using(npi)",
        [str(source / "providers.parquet")],
    )
    d.read_parquet(source / "rate_providers.parquet").create_view("rate_providers")
    q(
        """create temp table rates as select * replace(try_strptime(expiration_date,['%m/%d/%Y','%Y-%m-%d'])::date as expiration_date) from read_parquet(?)""",
        [str(source / "rates.parquet")],
    )
    q("create temp table held(rate_group_id bigint)")
    terms(d)
    q("create temp table allowed(role varchar,prefix varchar)")
    d.executemany(
        "insert into allowed values(?,?)",
        [
            (role, key)
            for (role,) in q("select distinct role from applicable").fetchall()
            for key in ROLES[role]
        ],
    )
    match(d, state)
    q(
        """create temp table fresh as select s.*,c.network,c.continuing,c.review,r.modifiers,r.billing_class,r.setting,
        r.negotiated_type,r.negotiation_arrangement,?::date as snapshot,? as source_sha,network_labels
        from supported s join catalog c using(plan_id,county) join rates r using(rate_group_id) join panels using(provider_group_id)""",
        [day, sha],
    )
    q("""create temp table sites as select distinct npi,postal,city,county,plan_id,shard,as_of,l.street,l.suite,l.accepting
        from local l semi join fresh using(npi,postal,city,county,plan_id,shard,as_of)""")
    require(
        not q(
            "from fresh semi join old_evidence using(plan_id,county) limit 1"
        ).fetchall(),
        "Overlap",
    )
    print(
        state,
        q(
            "select count(*),count(distinct npi),count(distinct plan_id),count(distinct(plan_id,county)),count(distinct(plan_id,county,code)) from fresh"
        ).fetchall(),
        flush=True,
    )
    return details


def save(d, state, folder, details, suffix="-sites"):
    q = d.execute
    q("create temp view evidence as from old_evidence union all by name from fresh")
    q("create temp view combined_units as from old_units union all by name from units")
    stats = q(
        """select count(*), count(distinct npi),count(distinct plan_id),count(distinct(plan_id,county)),count(distinct(plan_id,county,code)) from evidence"""
    ).fetchall()[0]
    with reservation(65000000):
        out = Path(
            tempfile.mkdtemp(
                prefix="ambetter-" + state.lower() + suffix + "-",
                dir=data_directory(ROOT / "reports/national-discovery"),
            )
        )
        for name in ["catalog", "identity_map"]:
            shutil.copyfile(folder / (name + ".parquet"), out / (name + ".parquet"))
        for name, table in [
            ("evidence", "evidence"),
            ("units", "combined_units"),
            ("secondary", "sites"),
        ]:
            q(
                "copy (from " + table + " order by all) to ? (compression zstd)",
                [str(out / (name + ".parquet"))],
            )
        details.update(
            panel=state + suffix,
            primary=str(folder),
            primary_sha=hashfile(folder / "evidence.json"),
            **({"nppes": ARCHIVE_SHA} if suffix == "-sites" else {}),
            zip_county=ZIP_SHA,
            primary_results=details.pop("results", details.get("combined_counts")),
            combined_counts=stats,
            files={p.name: hashfile(p) for p in out.glob("*.parquet")},
        )
        proof = out / "evidence.json"
        proof.write_text(json.dumps(details, indent=2))
        print(state, out, hashfile(proof), stats, flush=True)


def run():
    extra = addresses()
    meta = json.loads((PRIOR / "manifest.json").read_bytes())
    registry = hashfile(REG / "registry.parquet")
    for state in STATES:
        folder = Path(meta["regional_reviews"][state]["folder"])
        require(
            hashfile(folder / "evidence.json")
            == meta["regional_reviews"][state]["sha256"],
            "Input drift",
        )
        with duckdb.connect(config=CONFIG) as d:
            details = review(d, state, extra[state], folder, registry)
            save(d, state, folder, details)


if __name__ == "__main__":
    run()
