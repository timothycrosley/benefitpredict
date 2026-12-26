"""Private inferred routes for continuing HIOS IDs. Never transfer prior-year plan terms."""

import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from scripts.national_breadth import STAGE
from scripts.national_release import (
    KAISER_NC,
    KAISER_SC,
    SOURCES,
    SOUTH_CA,
    hashfile,
    read,
)
from scripts.national_verify import require
from scripts.wa_storage import ROOT

EVIDENCE = "exact disclosure ID, inferred network continuity"
INDEXES = {
    "https://healthy.kaiserpermanente.org/pricing/innetwork/nc/2026-12-01_KFHP-NC_index.json": "7fd6f59c09be1eb52db00371bc0455a2f38eaa82aa95f56894f52d06e1d5a436",
    "https://healthy.kaiserpermanente.org/pricing/innetwork/sc/2026-12-01_KFHP-SC_index.json": "541d803404ff3f9668d032aeeb0e24f5ec6708aa5211713f939b3af1e6ef8f58",
    "https://healthy.kaiserpermanente.org/pricing/innetwork/ma/2026-12-01_KFHP-MA_index.json": "bfa175cea69feeca8026e894aaf862b45f608fc9cbe2c92990852cdffed81b20",
    "https://mrf.mmsanalytics.com/talon-mrf-generation/tocs/spyglass/mountain-health-co-op/2026-12-02_mountain-health-co-op_master_index.json": "20c2469fe43cfbe3d985394e4c6264d23a4afc1b7b70a89dec920fd33835bc10",
    "https://bci.sapphiremrfhub.com/tocs/202612/2026-12-01_blue-cross-of-idaho_index.json": "e165cb3c423970f59d256510d238140ffc8d2f7cf7d03dd64ba2ff39db2d1f78",
    "https://antm-pt-prod-dataz-nogbd-nophi-us-east1.s3.amazonaws.com/wellpoint/2026-12-01_wellpoint_index.json.gz": "b06b0c2facb87293da2a18f5fba9dc12706283b9314e13f6c063ded8e626386e",
}


def base_id(plan):
    if (
        plan["plan_market_type"].lower() != "individual"
        or plan["plan_id_type"].lower() != "hios"
    ):
        return None
    pid = plan["plan_id"]
    if re.fullmatch(r"[0-9]{5}[A-Z]{2}[0-9]{7}", pid):
        return pid
    if re.fullmatch(r"38128ID[0-9]{7}01", pid):
        return pid[:14]
    return None


def verified_ids():
    sources = defaultdict(set)
    for r in read("pricecheck19/sources"):
        sources[r["source_without_query"]].add(r["sha256"])
    ids = defaultdict(lambda: defaultdict(set))
    for url, sha in INDEXES.items():
        path = ROOT / "cache/national-coverage" / (sha + ".json")
        require(hashfile(path) == sha, "Index drift")
        for group in json.loads(path.read_bytes())["reporting_structure"]:
            files = set()
            for f in group["in_network_files"]:
                matches = sources[f["location"].split("?")[0]]
                if len(matches) == 1:
                    files.update(matches)
            for plan in group["reporting_plans"]:
                if pid := base_id(plan):
                    ids[pid][url].update(files)
    catalog = {
        r["hios_id"]: r
        for r in read("parity20/reconciled")
        if r["identity"] == "catalog HIOS"
        and r["calculator_id"] == r["hios_id"]
        and r["year"] == "2027"
        and r["assignment"] == "exact"
    }
    retained = json.loads(Path("build/pricecheck19/meta.json").read_bytes())
    csv.field_size_limit(sys.maxsize)
    with SOURCES.open() as stream:
        for r in csv.DictReader(stream):
            pid = r["plan_id"]
            if pid[:7] not in {
                "40513CA",
                "94506DC",
                "38128ID",
                "61589ID",
                "72545MD",
                "90296MD",
            }:
                continue
            if pid not in catalog or pid not in ids or r["plan_year"] != "2027":
                continue
            if r["confidence"] != "exact" or r["network_basis"] != "2026 ID carryover":
                continue
            urls = r["toc_urls"].split("|")
            if not all(ids[pid].get(url) for url in urls):
                continue
            hashes = set(retained[pid][6])
            require(
                hashes and hashes <= set.union(*(ids[pid][url] for url in urls)),
                "Source drift " + pid,
            )
            require(
                r["state"] == pid[5:7] == catalog[pid]["state"]
                and pid in r["evidence"],
                "Plan drift",
            )
            yield (
                r["state"],
                pid,
                r["network_name"],
                catalog[pid]["network"],
                sorted(hashes),
                urls,
            )


def continuity(db):
    q = db.execute
    q("""create temp table approved(state varchar,plan_id varchar,historical_name varchar,
         current_label varchar,digests varchar[],indexes varchar[],primary key(state,plan_id))""")
    db.executemany("insert into approved values(?,?,?,?,?,?)", list(verified_ids()))
    q("""create table continuity(state varchar,county varchar,plan_id varchar,network varchar,
          evidence varchar,historical_name varchar,current_label varchar,indexes varchar[],
          primary key(state,county,plan_id))""")
    for (state,) in q("select distinct state from approved order by state").fetchall():
        folder = STAGE / state
        manifest = json.loads((folder / "data.json").read_bytes())
        for name in ("plans", "prices"):
            path = folder / (name + ".parquet")
            require(hashfile(path) == manifest["sha256"][path.name], "Release drift")
            db.read_parquet(str(path)).create_view("released_" + name, replace=True)
        q(
            """create or replace temp table matching as
             select a.*,p.county,p.network
             from approved a join released_plans p using(plan_id)
             join released_plans n on p.plan_id=n.plan_id and p.county=n.county
             where a.state=? and p.year=2026 and p.evidence='exact'
             and p.network_name=a.historical_name and n.year=2027 and n.network is null
             and coalesce(n.network_name,'')=a.current_label
             and not (a.state='CA' and p.county='06107')""",
            [state],
        )
        q("""create or replace temp table observed as
             select county,network,list(distinct digest) as seen from (
                 select distinct county,network,unnest(sources) as digest
                 from released_prices semi join matching using(county,network))
             group by county,network""")
        require(
            not q("""from released_prices semi join matching using(county,network)
            where coalesce(len(sources),0)=0 or len(sources)<>list_count(sources) limit 1""").fetchone(),
            "Missing price provenance",
        )
        if state == "CA":
            require(
                not q(
                    """from observed where seen<>[if(county in (from unnest(?)),?,?)]
                     limit 1""",
                    [SOUTH_CA, KAISER_SC, KAISER_NC],
                ).fetchone(),
                "Kaiser region mismatch",
            )
        q(
            """insert into continuity select state,county,plan_id,network,?,historical_name,current_label,indexes
             from matching join observed using(county,network) where list_has_all(digests,seen)""",
            [EVIDENCE],
        )
    require(
        not q("""from continuity anti join (from baseline where status='missing route')
        using(state,county,plan_id) limit 1""").fetchone(),
        "Continuity overwrites existing route",
    )
    return q(
        "select state,count(*),count(distinct plan_id) from continuity group by state order by state"
    ).fetchall()
