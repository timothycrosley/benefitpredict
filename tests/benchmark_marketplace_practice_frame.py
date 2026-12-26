"""Frozen office-link sample, weighted by service-cluster inclusion probability.

PYTHONPATH=.:src .venv/bin/python -B tests/benchmark_marketplace_practice_frame.py
Review only review.parquet and witnesses.parquet. Use link_adjudication after
independent judgments have been frozen. The historical practice loss bridge
selects panels only. Its witnesses do not enter this participation denominator.
"""

import hashlib
import json
import os
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_ambetter_choices import SOURCE, reviewed
from scripts.marketplace_practice_browser import DIGEST, FOLDER
from scripts.marketplace_rate_overlap import BASE, PIN, SCREENED, manifest
from tests.benchmark_marketplace_listing_evidence import h

SEED = "bp-centene-office-2026-12-25-v1"
LIMIT = 8
CONFIG = {
    "threads": 1,
    "memory_limit": "255MB",
    "preserve_insertion_order": False,
    "max_temp_directory_size": "0GB",
}
KEY = "plan_id,county,provider,city,role,code,cents"
CLUSTER = "plan_id,county,code"


def frame(db, k, m, before, after):
    q = db.execute
    files = [
        ("prior", BASE / k[:2] / "participation.parquet", before["sha256"]),
        ("kept", SOURCE / k[:2] / "participation.parquet", after["sha256"]),
    ]
    for name in ("useful", "observations"):
        f = k + "-" + name + ".parquet"
        files.append((name, h.BASE / f, m["files"][f]))
    for name, path, pin in files:
        h.require(h.hashfile(path) == pin, "Changed " + str(path))
        if name == "observations":
            db.read_parquet(path).create_view(name)
            continue
        q(
            f"""create table {name} as select distinct {KEY} from read_parquet(?)
           where source_sha=? and network=? and disclosure_level='product' and year=2027
            and state=? and basis='negotiated' and billing_class='professional' and modifier=''
            and setting='outpatient' and list_contains(string_split(service_codes,','),'11')""",
            [str(path), m["source"], m["network"], k[:2]],
        )
    q("create table rules(code varchar,role varchar)")
    db.executemany(
        "insert into rules values (?,?)",
        [
            (c, r)
            for (c,) in q("select distinct code from prior").fetchall()
            for r, mod, places in h.wa.rules("CPT" if c.isdigit() else "HCPCS", c)
            if not mod and "11" in places
        ],
    )
    q(f"""create table cohort as select p.*,case when d.plan_id is null then 'rejected' else 'retained' end decision
         from prior p semi join rules using(code,role) left join (from kept union from useful) d using({KEY})""")
    q(
        f"""create table clusters as select {CLUSTER},string_agg(distinct role,',' order by role) roles,
         count(*) links,countif(decision='retained') retained,
         case when retained=0 then 'rejected only' when retained=links then 'retained only' else 'mixed' end mix,
         sha256(to_json(row(?,?,plan_id,county,code))) cluster_id
         from cohort group by plan_id,county,code""",
        [SEED, k],
    )
    # Each service key belongs to exactly one stratum, even with multiple roles.
    q(
        """create table draw as select *,count(*) over w population,
          least(?,population) sampled,row_number() over(partition by roles,mix order by cluster_id) rn
          from clusters window w as (partition by roles,mix)
          qualify rn<=sampled""",
        [LIMIT],
    )
    q(
        f"""create table chosen as select ? as panel,cluster_id,sha256(to_json(row(cluster_id,provider,city,role,cents))) link_id,
          c.*,roles,mix,population,sampled from cohort c join draw using({CLUSTER})""",
        [k],
    )
    q(
        """insert into sample select panel,cluster_id,link_id,plan_id,county,code,role,provider,city,cents,'11',
         ?,?,decision,roles,mix,population,sampled from chosen""",
        [m["network"], m["source"]],
    )
    q(f"""insert into evidence select distinct link_id,org,npi,original_places,pos from chosen
         join observations using({KEY}) where pos='11'""")
    q(
        """insert into strata select ?,roles,mix,count(*),least(count(*),?),sum(links),sum(retained)
       from clusters group by roles,mix""",
        [k, LIMIT],
    )
    # Include every eligible link in the digest, irrespective of the sample draw.
    digest = hashlib.sha256()
    data = q(
        "select to_json(row(plan_id,county,provider,city,role,code,cents,decision)) from cohort order by all"
    )
    while rows := data.fetchmany(2048):
        digest.update(("\n".join(r[0] for r in rows) + "\n").encode())
    return {
        "population_sha256": digest.hexdigest(),
        "network": m["network"],
        "source": m["source"],
        "files": {name: [str(path), pin] for name, path, pin in files},
    }


def build():
    with h.reservation(40_000_000), duckdb.connect(config=CONFIG) as db:
        old = manifest()["states"]
        _, kept = reviewed()
        panels = h.checked(h.BASE / "summary.json", h.PIN)
        selected = h.checked(FOLDER / "report.json", DIGEST)["panels"]
        h.require(
            len(selected) == 16 and len({v["source"] for v in selected.values()}) == 16,
            "Panel count",
        )
        q = db.execute
        q("""create table sample(panel varchar,cluster_id varchar,link_id varchar,plan_id varchar,county varchar,
                 code varchar,role varchar,provider varchar,city varchar,cents bigint,pos varchar,network varchar,
                 source_sha varchar,decision varchar,roles varchar,mix varchar,population bigint,sampled bigint);
           create table evidence(link_id varchar,org varchar,npi varchar,original_places varchar,pos varchar);
           create table strata(panel varchar,roles varchar,mix varchar,population bigint,sampled bigint,
                   links bigint,retained bigint)""")
        pins = {}
        for k, m in sorted(selected.items()):
            h.require(m["source"] == panels[k]["source"], "Wrong panel source")
            pins[k] = frame(db, k, panels[k], old[k[:2]], kept[k[:2]])
            for table in (
                "prior",
                "kept",
                "useful",
                "rules",
                "cohort",
                "clusters",
                "draw",
                "chosen",
            ):
                q("drop table " + table)
            q("drop view observations")
        totals = q("""select sum(links),sum(retained),sum(links-retained),sum(population),count(*),sum(sampled)
                    from strata""").fetchone()
        h.require(totals[:4] == (943485, 314603, 628882, 123074), "Denominator drift")
        sample = q("""select count(*),countif(decision='retained'),countif(decision='rejected'),
            count(distinct cluster_id),count(distinct link_id) from sample""").fetchone()
        h.require(sample[3] == totals[-1] and sample[0] == sample[-1], "Sample drift")
        h.require(
            not q(
                "select 1 from sample anti join evidence using(link_id) limit 1"
            ).fetchone(),
            "Missing identity witness",
        )
        out = Path(
            tempfile.mkdtemp(prefix="practice-frame-", dir=h.data_directory(h.OUT))
        )
        files = {}
        for filename, sql in [
            (
                "review",
                "select * exclude(decision,roles,mix,population,sampled) from sample order by link_id",
            ),
            ("witnesses", "from evidence order by all"),
            (
                "weights",
                "select link_id,cluster_id,panel,roles,mix,decision,population,sampled,population/sampled weight from sample order by link_id",
            ),
            ("strata", "from strata order by all"),
        ]:
            path = out / (filename + ".parquet")
            q(f"copy ({sql}) to ? (format parquet,compression zstd)", [str(path)])
            files[path.name] = h.hashfile(path)
        receipt = {
            "inputs": pins,
            "panels": DIGEST,
            "pre": PIN,
            "old": SCREENED,
            "pos": h.PIN,
            "files": files,
            "seed": SEED,
            "limit": LIMIT,
            "script": h.hashfile(Path(__file__)),
            "totals": dict(
                zip(
                    [
                        "links",
                        "retained",
                        "rejected",
                        "clusters",
                        "strata",
                        "sample_clusters",
                    ],
                    totals,
                    strict=True,
                )
            ),
            "sample": dict(
                zip(
                    ["links", "retained", "rejected", "clusters", "unique_links"],
                    sample,
                    strict=True,
                )
            ),
            "witnesses": q("select count(*) from evidence").fetchone()[0],
            "sampling": "Fixed hash ranks within panel, ordered role set and retained-only, rejected-only or mixed service key. All links per sampled plan-county-code, weight population/sample. Witness rows are not votes.",
            "limits": "Frozen product participation POS11 only. No independent adjudication or production comparison. Unknown judgments must remain unresolved. No credit.",
            "credit": 0,
            "adjudicated": 0,
        }
        manifest_path = out / "report.json"
        manifest_path.write_text(json.dumps(receipt, indent=2))
        print(
            out,
            h.hashfile(manifest_path),
            receipt["totals"],
            receipt["sample"],
            receipt["witnesses"],
        )


def link_adjudication(db, folder, pin, judgments, judgment_pin):
    """Link one pinned independent judgment per sample link after unblinding.

    The caller holds an SSD reservation. Return weighted link totals by arm,
    retaining missing judgments as unresolved. Use whole clusters for variance.
    Design weights recover cluster counts. Calibrated link estimates additionally
    use the known link count for each decision within each sampling stratum.
    """
    report = h.checked(folder / "report.json", pin)
    for name in ["review", "weights", "strata"]:
        path = folder / (name + ".parquet")
        h.require(h.hashfile(path) == report["files"][path.name], "Frame drift")
        db.read_parquet(path).create_view(name)
    h.require(h.hashfile(judgments) == judgment_pin, "Judgment drift")
    db.read_parquet(judgments).create_view("judgments")
    q = db.execute
    h.require(
        not q("""select 1 from judgments j left join review r using(link_id)
       where r.link_id is null or j.verdict is null or j.verdict not in ('supported','invalid','unresolved')
       limit 1""").fetchone(),
        "Unknown link or judgment",
    )
    h.require(
        not q(
            "select 1 from judgments group by link_id having count(*)>1 limit 1"
        ).fetchone(),
        "Duplicate judgment",
    )
    return q("""with estimates as (
        select w.decision,coalesce(j.verdict,'unresolved') assessment,w.weight,
          (case when w.decision='retained' then s.retained else s.links-s.retained end)
            / count(*) over(partition by w.panel,w.roles,w.mix,w.decision) calibrated
        from weights w join review r using(link_id,cluster_id)
        join strata s on w.panel=s.panel and w.roles=s.roles and w.mix=s.mix
        left join judgments j using(link_id))
        select decision,assessment,count(*) links,sum(weight) design_links,
          sum(calibrated) calibrated_links from estimates group by all order by all""").fetchall()


if __name__ == "__main__":
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    build()
