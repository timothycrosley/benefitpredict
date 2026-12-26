"""Private product-level supplements. Provider IDs are local to each supplement."""

import argparse
import csv
import hashlib
import json
import tempfile
from dataclasses import dataclass
from datetime import date

import duckdb

from scripts.broad_release import load_units, scanner, screen
from scripts.broad_roster import RESULTS
from scripts.national_breadth import STAGE
from scripts.national_release import (
    BASE,
    CODES,
    OUT,
    SNAPSHOT,
    SOURCES,
    hashfile,
    link_tables,
    read,
    screen_practices,
)
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation


@dataclass(frozen=True)
class Review:
    state: str
    network: str
    name: str
    products: tuple[str, ...]
    index: str
    index_sha: str
    digest: str
    segment: str = ""


REVIEWS = {
    "GA": Review(
        "GA",
        "GAN001",
        "Premier",
        ("70893GA001", "70893GA003"),
        "https://www.centene.com/content/dam/centene/Centene%20Corporate/json/DOCUMENT/2026-12-03_ambetter_index.json",
        "e874729173aeabb388d93d00c714147522b05b41071f524905ec8219528342e0",
        "bdd51118ed600e8c33ebfe3ad54c5cce1dc91faaa4af1d04ab918e35db906c67",
    ),
    "TX": Review(
        "TX",
        "TXN011",
        "Individual Exchange Benefit Plan Network",
        ("40220TX008", "40220TX009"),
        "https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/2026-12-01/2026-12-01_UnitedHealthcare-of-Texas-Inc_index.json",
        "4de7fa6faf130433a54930ce2031fb82e719b8281765aa991f17f45c1240efb9",
        "3b7f7b7cf8ab140fc359dc1588424407058994b645d6ec1a877f5559ec6705e8",
        "Texas-Provider-Network",
    ),
    "FL": Review(
        "FL",
        "FLN011",
        "Individual Exchange Benefit Plan Network",
        ("68398FL003", "68398FL006"),
        "https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/2026-12-01/2026-12-01_UnitedHealthcare-of-Florida-Inc_index.json",
        "7ecc487f86be299daa678e516abcdb50a288f1bd4e327a26b41f58998862658c",
        "dce9acb43c342501417d4c511973133f77d05db2a9cd369358c0eef646ef0391",
        "Florida-Provider-Network",
    ),
    "NY": Review(
        "NY",
        "NYN001",
        "NYSOH_MED1",
        tuple(
            f"25303NY{n:03d}" for n in (1, 2, 3, 4, 9, 11, 14, 17, 20, 55, 56, 61, 62)
        ),
        "https://www.centene.com/content/dam/centene/Centene%20Corporate/json/DOCUMENT/2026-12-03_fidelis_index.json",
        "baa340af3850781748531dbc3dda44c9412f14f1587d40132bb06e02f07a66d6",
        "f55eaefb9a9b2a34001a2fd905c31ce76762b09e35eac860d3eb4fbc4e5c4db8",
    ),
}
SCOPE = "provider scope unverified"
EVIDENCE = "inferred product match"


def product_file(index, product, segment=""):
    urls = set()
    for group in index["reporting_structure"]:
        if any(
            p["plan_id_type"].lower() == "hios"
            and p["plan_market_type"] == "individual"
            and p["plan_id"] == product
            and (not segment or p["plan_name"] == segment)
            for p in group["reporting_plans"]
        ):
            if not group.get("in_network_files"):
                return None
            urls.update(f["location"] for f in group["in_network_files"])
    return next(iter(urls)) if len(urls) == 1 else None


def evidence(path, review):
    require(hashfile(path) == review.index_sha, "Unexpected index")
    index = json.loads(path.read_bytes())
    urls = {product_file(index, p, review.segment) for p in review.products}
    require(len(urls) == 1 and None not in urls, "Ambiguous products")
    url = urls.pop()
    require(
        {
            r["sha256"]
            for r in read("pricecheck19/sources")
            if r["source_without_query"] == url
        }
        == {review.digest},
        "Source mismatch",
    )
    metadata = json.loads((OUT / review.digest / "meta.json").read_bytes())
    updated = date.fromisoformat(metadata["last_updated_on"])
    require(
        0 <= (SNAPSHOT - updated).days <= 365
        and metadata["checks"]
        and not any(c["missing_rosters"] for c in metadata["checks"]),
        "Roster or date",
    )
    with SOURCES.open() as f:
        records = [
            r
            for r in csv.DictReader(f)
            if r["plan_id"][:10] in review.products
            and r["plan_year"] == "2027"
            and r["network_id"] == review.network
        ]
    require(
        {r["plan_id"][:10] for r in records} == set(review.products), "Missing product"
    )
    rule = "product-union" if review.segment else "product-single"
    reconciled = {
        r["hios_id"]: r
        for r in read("parity20/reconciled")
        if r["year"] == "2027"
        and r["identity"] == "catalog HIOS"
        and r["hios_id"] == r["calculator_id"]
        and r["state"] == review.state
    }
    for r in records:
        plan = reconciled[r["plan_id"]]
        require(plan["assignment"] == "recovered: " + rule, "Assignment mismatch")
        if review.segment or plan["cms_network_id"]:
            require(
                plan["cms_plan_match"] == "True"
                and plan["cms_network_id"] == review.network,
                "Conflicting CMS network",
            )
        require(
            r["network_basis"] == "2027"
            and r["state"] == review.state
            and r["network_name"] == review.name
            and r["toc_urls"] == review.index
            and url in r["in_network_urls"].split("|")
            and r["rule"] == rule,
            "Conflicting product evidence",
        )
    return sorted({r["plan_id"] for r in records}), updated, url


def expand(db, review, key, scan, cache):
    q = db.execute
    for table in ("raw", "names", "local_rates", "screened"):
        q("drop table " + table)
    sources = [
        h for (h,) in q("select distinct digest from files order by digest").fetchall()
    ]
    dirs = [(cache / "prices" if h == review.digest else RESULTS) / h for h in sources]
    counts = {d.name: int((d / "count").read_text()) for d in dirs}
    load_units(db, review.state, counts, scan, [d for d in dirs if counts[d.name]])
    screen(db)
    q(
        """insert into prices
         select code,network,county,provider_id,basis,role,modifier,
                list(distinct cents order by cents),snapshot,
                'provider scope unverified',list(distinct digest order by digest)
         from joined where network=? group by all""",
        [key],
    )
    q("""insert into providers
         select county,null,provider_id,provider,city from directory
         anti join providers using(county,provider_id)""")
    for provider, city in q("""select distinct provider,city from providers
        semi join prices using(county,provider_id)""").fetchall():
        scan.string(provider)
        scan.string(city)


def supplement(db, ids, updated, scan, review, cache=None):
    q = db.execute
    hashes = sorted(set(link_tables(db, review.state)) | {review.digest})
    old = str(STAGE / review.state / "plans.parquet")
    require(
        not q(
            """(from plans except all from read_parquet(?)) union all
        (from read_parquet(?) except all from plans) limit 1""",
            [old, old],
        ).fetchone(),
        "Catalog drift",
    )
    key = hashlib.sha256(
        f"{review.state}/2027/{review.network}/{review.digest}".encode()
    ).hexdigest()[:20]
    require(not q("from files where network=? limit 1", [key]).fetchone(), "Collision")
    q(
        """update plans set network=?, evidence=? where year=2027 and network is null
         and coalesce(network_name,'') in (?,?) and plan_id in (from unnest(?))""",
        [key, EVIDENCE, review.name, "" if review.state == "NY" else review.name, ids],
    )
    require(
        q("select count(distinct plan_id) from plans where network=?", [key]).fetchone()
        == (len(ids),),
        "Missing plan",
    )
    q("insert into files values (?,?,?,?)", [key, review.digest, updated, SCOPE])
    q(
        """create temp table raw as select *,left(parse_filename(filename),64) digest
         from read_parquet(?,filename=true)""",
        [[str(BASE / review.state / (h + ".parquet")) for h in hashes]],
    )
    screen_practices(db, review.state, scan)
    q(
        """create temp table prices as
         select code,network,county,provider_id,basis,role,modifier,
           list(distinct cents order by cents) cents, snapshot,scope,[digest] as sources
         from screened join providers using(county,org) where network=? group by all""",
        [key],
    )
    codes = {c for (c,) in q("select distinct code from prices").fetchall()}
    require(bool(codes) and codes <= set(CODES), "Unexpected code")
    if cache:
        expand(db, review, key, scan, cache)
    q("delete from plans where network is distinct from ?", [key])
    q("""delete from providers p where not exists (select 1 from prices r
         where r.county=p.county and r.provider_id=p.provider_id)""")
    for (city,) in q("select distinct city from providers").fetchall():
        scan.string(city)
    return key


def run(review, cache=None):
    with (
        reservation(5_000_000_000) as root,
        duckdb.connect(
            config={
                "threads": 6,
                "memory_limit": "28GB",
                "max_temp_directory_size": "0GB",
            }
        ) as db,
    ):
        ids, updated, url = evidence(
            ROOT / "cache/national-coverage" / (review.index_sha + ".json"), review
        )
        key = supplement(db, ids, updated, scanner(), review, cache)
        folder = data_directory(
            tempfile.mkdtemp(
                prefix=review.state + "-product-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        q = db.execute
        for table, columns, order in [
            ("plans", "*", "county,plan_id"),
            ("providers", "* exclude(org)", "county,provider_id"),
            ("prices", "*", "code,network,county,provider_id,basis,role,modifier"),
        ]:
            path = str(folder / (table + ".parquet"))
            q(
                f"copy (select {columns} from {table} order by {order}) to ? (format parquet,compression zstd)",
                [path],
            )
            require(
                not q(
                    f"""(select {columns} from {table} except all from read_parquet(?))
                union all (from read_parquet(?) except all select {columns} from {table}) limit 1""",
                    [path, path],
                ).fetchone(),
                table,
            )
        counts = q("""select count(*),count(distinct plan_id),count(distinct county)
            from plans semi join prices using(county,network)""").fetchone()
        result = {
            "breadth_cache": cache.name if cache else None,
            "state": review.state,
            "network_name": review.name,
            "network": key,
            "source": url,
            "digest": review.digest,
            "index": review.index,
            "index_sha256": review.index_sha,
            "evidence": EVIDENCE,
            "scope": SCOPE,
            "provider_ids": "supplement only",
            "priced_offerings": counts[0],
            "priced_plans": counts[1],
            "counties": counts[2],
            "sha256": {p.name: hashfile(p) for p in folder.glob("*.parquet")},
        }
        (folder / "manifest.json").write_text(json.dumps(result, indent=2))
        print(folder, counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("states", nargs="*", default=["GA"])
    for state in parser.parse_args().states:
        run(REVIEWS[state])
