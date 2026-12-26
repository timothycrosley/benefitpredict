"""Build an offline, anonymous browser for the private contract evidence queue."""

import base64
import gzip
import json
import tempfile
from pathlib import Path

import duckdb

from benefitpredict.alternatives import _REVIEW_SCOPE
from scripts.marketplace_alternative_coverage import INDEX, PIN
from scripts.marketplace_alternative_index import (
    CONFIG,
    OUT,
    checked,
    data_directory,
    hashfile,
    require,
    reservation,
)

CONTRACTS = OUT / "contract-scope-k5rn03fr"
DIGEST = "50b23ee6dba0e7f4c481790b55e3ed442d88d8f899464b0bee10ac23b48fe065"


def packed(obj):
    data = json.dumps(obj, separators=(",", ":")).encode()
    return base64.b64encode(gzip.compress(data, compresslevel=4, mtime=0)).decode()


def export(d, panel, meta, receipt):
    src = meta["source"]
    p = INDEX / (panel + ".parquet")
    t = CONTRACTS / (src + ".parquet")
    require(
        hashfile(p) == meta["sha"]
        and hashfile(t) == receipt["sha"]
        and meta["raw"] == receipt["witness"],
        "Drift",
    )
    d.read_parquet(str(p)).create_view("a")
    d.read_parquet(str(t)).create_view("t")
    q = d.execute
    q(
        f"""create table targets as
      select distinct county,plan_id,code,pos,role,org,npi,provider_group_id,cents,
       raw_cents,original_places,expires,network_labels,snapshot,
       dense_rank() over(order by code,pos,role,org,npi,provider_group_id,cents,raw_cents,original_places,expires,network_labels)-1 id
       from a where panel=? and network=? and source_sha=? and {_REVIEW_SCOPE}""",
        [panel, meta["network"], src],
    )
    count, snaps, date = q(
        "select count(*),count(distinct snapshot),min(snapshot) from targets"
    ).fetchone()
    if not count:
        return None, None
    require(snaps == 1 and date, "Ambiguous snapshot")
    q(
        """create table anchors as select distinct * exclude(county,plan_id) from targets"""
    )
    q(
        """create table joined as select a.id,a.provider_group_id anchor_group,a.cents anchor,a.role,
          t.pos,t.provider_group_id,t.cents,t.expiry_day,t.places,t.setting,t.term_scope,
          coalesce(array_to_string(try_cast(t.mods as varchar[]),','),'') modifier,
          t.provider_group_id=a.provider_group_id and t.term_scope='unmodified' and t.cents=a.cents
          and list_sort(a.network_labels)=list_sort(t.network_names)
          and list_sort(string_split(a.original_places,','))=list_sort(t.places)
          and t.expiry_day=a.expires and t.setting='outpatient' matches_anchor
       from anchors a join t using(npi,org,code,pos)
       where panel=? and term_scope in ('unmodified','modifier-specific')""",
        [panel],
    )
    require(
        not q("""with checked as (select id,bool_or(matches_anchor) ok,
       list(distinct cents order by cents) filter(term_scope='unmodified') amounts from joined group by id)
       select 1 from anchors left join checked using(id) where ok is distinct from true or amounts is distinct from raw_cents limit 1""").fetchone(),
        "Anchor mismatch",
    )
    scopes = []
    groups = {}
    cur = q("""select id,role,pos,anchor_group,anchor,provider_group_id,modifier,cents,
        expiry_day::varchar,array_to_string(places,','),setting from joined order by all""")
    while batch := cur.fetchmany(4096):
        for i, role, pos, original, anchor, gid, *rest in batch:
            if i == len(scopes):
                groups = {}
                scopes.append(
                    {
                        "role": role,
                        "pos": pos,
                        "group": 1,
                        "anchor": anchor,
                        "terms": [],
                    }
                )
                groups[original] = 1
            scopes[i]["terms"].append([groups.setdefault(gid, len(groups) + 1), *rest])
    listings = {}
    for county, pid, code, ids in q(
        "select county,plan_id,code,list(distinct id order by id) from targets group by all order by all"
    ).fetchall():
        listings.setdefault(county, {}).setdefault(pid, {})[code] = ids
    stats = q(
        """select count(distinct(plan_id,county)),count(distinct(plan_id,county,code)),count(distinct id) from targets"""
    ).fetchone()
    require(stats[2] == len(scopes), "Scope mismatch")
    return {
        "state": panel[:2],
        "panel": panel,
        "network": meta["network"],
        "url": meta["url"],
        "sha": src,
        "snapshot": date.isoformat(),
        "data": packed({"listings": listings, "scopes": scopes}),
    }, stats


def render(out, data):
    template = Path(__file__).with_name("marketplace_contracts.html").read_text()
    require(template.count("__PAYLOAD__") == 1, "Wrong template")
    path = out / "contracts.html"
    with path.open("x") as html:
        html.write(template.replace("__PAYLOAD__", data))
    return hashfile(path)


def build():
    idx = checked(INDEX / "report.json", PIN)
    contracts = checked(CONTRACTS / "report.json", DIGEST)
    require(contracts["index"] == PIN, "Wrong parent")
    panels = []
    stats = {}
    for k, m in sorted(idx.items()):
        with duckdb.connect(config=CONFIG) as d:
            payload, counts = export(d, k, m, contracts["sources"][m["source"]])
        stats[k] = counts
        if payload:
            panels.append(payload)
        print(k, counts, flush=True)
    with reservation(100000000):
        out = Path(
            tempfile.mkdtemp(prefix="contract-browser-", dir=data_directory(OUT))
        )
        data = out / "payload.txt"
        data.write_text(packed({"panels": panels}))
        html = render(out, data.read_text())
        (out / "summary.json").write_text(
            json.dumps(
                {
                    "html": html,
                    "index": PIN,
                    "contracts": DIGEST,
                    "payload": hashfile(data),
                    "panels": stats,
                    "verified_gains": 0,
                },
                indent=2,
            )
        )
        print(out, hashfile(out / "summary.json"))


if __name__ == "__main__":
    build()
