"""Cross-state Ambetter price evidence, retaining issuer and network confidence separately."""

import csv
import hashlib
import json
import sys
import tempfile
from collections import Counter
from compression import zstd
from pathlib import Path

import duckdb

from scripts.broad_release import scanner
from scripts.broad_roster import ROLES
from scripts.marketplace_ambetter_ky import CATALOG, ENTITY, INDEX, PIN
from scripts.marketplace_ambetter_ky_rates import SOURCES, cache, url
from scripts.marketplace_bcbstx_rates import codes
from scripts.marketplace_bcbstx_verify import terms
from scripts.marketplace_floridablue_verify import match
from scripts.national_breadth import STAGE
from scripts.national_prices import BASE
from scripts.national_registry import REG
from scripts.national_release import hashfile, screen_practices
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

SHARED = "63cc26117e8103ac8e6647d76d4d8ab894e854096a8f63e90bf9d66f06610e96"
PRELIMINARY = {"PA", "NJ", "NV"}


EXTRA = {
    "GA-premier": ("Premier", "Exchange GA", "e0ef1e2732d782110b2d"),
    "GA-wellstar": (
        "Wellstar SELECT",
        "Exchange Select Wellstar",
        "0930128b26ff71d8896e",
    ),
    "GA-plus": ("Plus SELECT", "Exchange Select Plus", "3b9cb9ade91f88a055bb"),
    "GA-candler": (
        "St. Joseph's Candler SELECT",
        "Exchange Select St Joseph Chandler",
        "7407c30f813ce370a468",
    ),
    "TX-value": ("Value", "Exchange Value", "a3da01785b32a961788f"),
}
GA_DIR = ROOT / "reports/national-coordination/discovery/ga-70893-v1-yd_5o0m7"
GA_TYPED = "bc0482ceca12140b6b40b50762c96bad8658570455814b9b892b5968bd74f18b"
GA_REVIEW = "dc171fe205239d6850bbf93b6c0fbf7ef24ea716264fe05fa912891d16bec1e3"


def georgia(panel, folder, labels):
    require(
        hashfile(GA_DIR / "typed.json") == GA_TYPED
        and hashfile(GA_DIR / "review.json") == GA_REVIEW,
        "Georgia report mismatch",
    )
    proof = json.loads((GA_DIR / "typed.json").read_bytes())
    report = json.loads((GA_DIR / "review.json").read_bytes())
    _, _, sha, practice, catalog = SOURCES["GA"]
    require(
        proof["source"] == sha
        and proof["inputs"]["catalog"] == catalog
        and proof["inputs"]["practices"] == practice
        and proof["inputs"]["addresses"] == hashfile(folder / "addresses.parquet")
        and proof["registry_sha256"] == hashfile(REG / "registry.parquet")
        and proof["directory_report_sha256"] == GA_REVIEW,
        "GA input drift",
    )
    name, label, network = EXTRA[panel]
    spec = report["products"][name]
    require(
        network == spec["candidate_key"]
        and label == spec["candidate_label"]
        and report["tic"]["labels"][label]["groups"]
        == sum(label in names for names in labels.values())
        and len(labels) == proof["billing"]["reference_groups"],
        "GA groups",
    )
    return {
        k: proof["plans"][k]
        for k in spec["plans"]
        if k != "70893GA0030076" and not proof["plans"][k].get("held")
    }


DUAL = {
    "IA": ["Exchange Core National", "Exchange Solutions"],
    "KS": ["Exchange KA", "Exchange Solutions"],
}


def panel_label(panel):
    if panel in DUAL:
        return DUAL[panel][0]
    return EXTRA[panel][1] if panel in EXTRA else "Exchange " + panel


def network_match(state, labels):
    # The Kentucky reader proves single-network terms. Here a reference
    # can explicitly name the exchange alongside a second business line.
    if state == "IL":
        return labels == ["Exchange IL"]
    if state in DUAL:
        return sorted(labels) == DUAL[state]
    return panel_label(state) in labels and (state != "NV" or labels == ["Exchange NV"])


def routes(panel, index, plans, catalog, continuity, review=None):
    state = panel[:2]
    require(
        index["last_updated_on"] == "2026-12-03"
        and index["reporting_entity_name"] == ENTITY,
        "Index metadata",
    )
    links = Counter()
    for row in index["reporting_structure"]:
        if not row.get("in_network_files"):
            continue
        for p in row["reporting_plans"]:
            product = p["plan_id"]
            if (
                product[5:7] != state
                or p["plan_id_type"] != "hios"
                or p["plan_market_type"] != "individual"
                or p["issuer_name"] != "Ambetter from Centene"
            ):
                continue
            if [f["location"] for f in row["in_network_files"]] == [url(state)]:
                links[product, p["plan_name"]] += 1
    for key, title, county, network, name in catalog:
        if key not in plans:
            continue
        if state == "NV" and not key.startswith(("45142NV001", "45142NV003")):
            continue
        if state == "PA":
            title = title.removeprefix("Ambetter ")
        if title != plans[key]:
            continue
        tic_name = "Ambetter " + state + " " + title
        if panel in EXTRA:
            product, _, expected = EXTRA[panel]
            if (
                name != product
                or network != expected
                and not (panel == "GA-premier" and network is None)
            ):
                continue
            network = expected
            if state == "GA":
                if key == "70893GA0030076" or key not in review:
                    continue
                r = review[key]
                require(
                    r["network"] == name
                    and r["product"] == key[:10]
                    and county in r["fips"]
                    and r["source"] in ("grid", "directory"),
                    "GA plan conflict",
                )
                tic_name = r["tic_name"]
            elif not key.startswith("87226TX"):
                continue
        if links[key[:10], tic_name] != 1:
            continue
        if panel in EXTRA:
            yield (
                key,
                title,
                county,
                network,
                None,
                "inferred product match"
                if panel == "GA-premier"
                else "network-name match",
            )
            continue
        if state == "IL":
            if name == "Ambetter Open" and network == "ILN001":
                yield key, title, county, network, None, "inferred product match"
            continue
        if state in PRELIMINARY:
            area = continuity.get((key, county))
            if (
                not area
                or area["partial"] != "0"
                or area["prior_name"] != "Premier"
                or area["network"] != state + "N001"
                or area["level"] != "inferred product link"
            ):
                continue
            network = area["network"]
            continuing = area["scope"] == "same plan network area and ZIPs"
            status = area["review"]
        else:
            if name != "Premier" or (state == "TX" and not key.startswith("29418TX")):
                continue
            continuing = None
            status = "retained catalog"
        yield key, title, county, network, continuing, status


def acquire(state, folder, areas):
    require(
        hashfile(folder / "evidence.json") == SHARED
        and hashfile(areas) == PIN["areas"]
        and hashfile(CATALOG) == PIN["plans"],
        "Prior evidence drift",
    )
    proof = json.loads((folder / "evidence.json").read_bytes())
    require(
        all(hashfile(folder / f) == h for f, h in proof["files"].items()),
        "Directory drift",
    )
    with zstd.open(ROOT / "archive/blobs/e8" / (INDEX + ".json.zst"), "rb") as f:
        raw = f.read()
    require(hashlib.sha256(raw).hexdigest() == INDEX, "Index drift")
    plans = {
        r["plan_id"]: r["marketing_name"]
        for r in json.loads(CATALOG.read_bytes())
        if r["plan_id"][5:7] == state
        and 2027 in r["years"]
        and r["plan_id_type"] == "HIOS-PLAN-ID"
        and r["network"] == [{"network_tier": "PREFERRED"}]
    }
    with areas.open() as f:
        prior = {
            (r["hios_id"], r["county"]): r
            for r in csv.DictReader(f)
            if r["state"] == state
        }
    return json.loads(raw), plans, prior


def illinois_catalog(cat):
    from scripts.marketplace_il_areas import PIN as IL_PIN
    from scripts.marketplace_il_areas import eligible

    require(hashfile(cat) == IL_PIN, "Illinois area proof")
    for row in json.loads(cat.read_bytes())["pairs"]:
        if row["issuer"] != "27833":
            continue
        ok, label = eligible(row, {})
        if not ok:
            continue
        key = row["hios_id"]
        require(
            row["year"] == 2027
            and row["state"] == "IL"
            and key[:10] in ("27833IL014", "27833IL015")
            and row["issuer_sbc"] == f"https://api.centene.com/SBC/2027/{key}-01.pdf",
            "Illinois issuer identity",
        )
        yield key, row["name"], row["county"], row["network"], label


def run(panel, folder, areas):
    state = panel[:2]
    index, plans, prior = acquire(state, folder, areas)
    _, day, sha, practice_hash, plan_hash = SOURCES[state]
    practice = BASE / state / (sha + ".parquet")
    cat = (
        (ROOT / "staging/national-coverage/il-issuer-areas-_sph55x2/review.json")
        if state == "IL"
        else STAGE / state / "plans.parquet"
    )
    require(
        hashfile(practice) == practice_hash and hashfile(cat) == plan_hash,
        "Catalog or practice drift",
    )
    source = cache(state)
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "1750MB",
            "preserve_insertion_order": False,
            "max_temp_directory_size": "0GB",
        }
    ) as d:
        q = d.execute
        catalog = (
            list(illinois_catalog(cat))
            if state == "IL"
            else q(
                "select distinct plan_id,name,county,network,network_name from read_parquet(?) where year=2027 and plan_id in (from unnest(?))",
                [str(cat), list(plans)],
            ).fetchall()
        )
        all_labels = json.loads((source / "groups.json").read_bytes())
        review = georgia(panel, folder, all_labels) if state == "GA" else None
        records = list(routes(panel, index, plans, catalog, prior, review))
        if state == "IL":
            require(
                len(records) == len({(r[0], r[2]) for r in records}) == 597
                and len(plans) == 25
                and {r[0] for r in records} == plans.keys()
                and len(all_labels) == 1463
                and all(network_match(state, v) for v in all_labels.values()),
                "Incomplete Illinois roster",
            )
        if review is not None:
            require(
                {(r[0], r[2]) for r in records}
                == {(k, c) for k, r in review.items() for c in r["fips"]},
                "GA title gap",
            )

        require(
            records and len({r[3] for r in records}) == 1 and records[0][3],
            "No unique panel",
        )
        network = records[0][3]
        q(
            "create temp table catalog(plan_id varchar,name varchar,county varchar,network varchar,continuing boolean,review varchar)"
        )
        d.executemany("insert into catalog values(?,?,?,?,?,?)", records)
        print(state, "catalog", len(records), flush=True)
        q("create temp view plans as select distinct county,network from catalog")
        q(
            "create temp table files as select ? as network,? as digest,?::date as snapshot,'provider scope unverified' as scope",
            [network, sha, day],
        )
        q(
            "create temp table raw as select *,? digest from read_parquet(?)",
            [sha, str(practice)],
        )
        screen_practices(d, state, scanner())
        q("alter table providers rename to identity_map")
        q(
            """create temp table target as select county,provider_id,role,code,cents from screened join identity_map using(county,org)
             where basis='negotiated' and modifier='' and code in (from unnest(?))""",
            [codes()],
        )
        labels = [(int(k), v) for k, v in all_labels.items() if network_match(panel, v)]
        require(labels, "Missing explicit exchange group")
        q("create temp table panels(provider_group_id bigint,network_labels varchar[])")
        d.executemany("insert into panels values(?,?)", labels)
        q(
            """create temp table directory as select npi,city,postal,as_of,shard,plan_id,'INDIVIDUAL' as kind,'PREFERRED' as tier
             from read_parquet(?) a join read_parquet(?) m using(plan_set) semi join catalog using(plan_id)
             where a.state=?""",
            [
                str(folder / "addresses.parquet"),
                str(folder / "memberships.parquet"),
                state,
            ],
        )
        q(
            """create temp table registered as from read_parquet(?) semi join directory using(npi) where state=? and kind='1'""",
            [str(REG / "registry.parquet"), state],
        )
        q(
            """create temp table providers as from read_parquet(?) semi join panels using(provider_group_id)
            semi join registered using(npi)""",
            [str(source / "providers.parquet")],
        )
        d.read_parquet(source / "rate_providers.parquet").create_view("rate_providers")
        q(
            """create temp table rates as select * replace(try_strptime(expiration_date,['%m/%d/%Y','%Y-%m-%d'])::date as expiration_date)
            from read_parquet(?)""",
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
            """create temp table evidence as select s.*,c.network,c.continuing,c.review,r.modifiers,r.billing_class,r.setting,
           r.negotiated_type,r.negotiation_arrangement,?::date as snapshot,? as source_sha,network_labels
           from supported s join catalog c using(plan_id,county) join rates r using(rate_group_id) join panels using(provider_group_id)""",
            [day, sha],
        )
        results = q("""select continuing,review,count(distinct plan_id),count(distinct(plan_id,county)),count(distinct(plan_id,county,code)),
            count(distinct(plan_id,county,code)) filter(practices>=3),count(distinct(plan_id,county)) filter(code='99213')
            from units join catalog using(plan_id,county,network) group by all order by all""").fetchall()
        print(state, results, flush=True)
        registry = hashfile(REG / "registry.parquet")
        with reservation(210_000_000):
            out = Path(
                tempfile.mkdtemp(
                    prefix="ambetter-" + panel.lower() + "-",
                    dir=data_directory(ROOT / "reports/national-discovery"),
                )
            )
            for name in ["units", "catalog", "identity_map", "evidence"]:
                q(
                    "copy (from " + name + " order by all) to ? (compression zstd)",
                    [str(out / (name + ".parquet"))],
                )
            (out / "evidence.json").write_text(
                json.dumps(
                    {
                        "state": state,
                        **(
                            {"panel": panel, "label": panel_label(panel)}
                            if panel in EXTRA
                            else {}
                        ),
                        **(
                            {"typed": GA_TYPED, "review": GA_REVIEW}
                            if state == "GA"
                            else {}
                        ),
                        "network": network,
                        "inputs": SOURCES[state],
                        "registry": registry,
                        "index": INDEX,
                        "sha256": sha,
                        "url": url(state),
                        "directory": str(folder),
                        "directory_hash": SHARED,
                        "source": str(source),
                        "scope": "Product only. Private source-local practice IDs. No direct link or verified offer.",
                        "results": results,
                        "files": {p.name: hashfile(p) for p in out.glob("*.parquet")},
                    },
                    indent=2,
                )
            )
            print(out, flush=True)


if __name__ == "__main__":
    run(sys.argv[1], *map(Path, sys.argv[2:]))
