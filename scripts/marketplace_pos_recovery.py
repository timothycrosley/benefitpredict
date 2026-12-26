"""Private POS waterfall, compare original and restricted links without overwriting sources."""

import json
import tempfile
from pathlib import Path

import duckdb

from scripts.broad_roster import wa
from scripts.marketplace_ambetter_choices import SOURCE, reviewed
from scripts.marketplace_rate_overlap import BASE, load_panel, manifest, project
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

KEY = "plan_id,county,provider,city,role,code,cents,service_codes"
TX = BASE.parent / "ambetter-tx-recheck-iyo95sqs/TX/participation.parquet"


def count(d, table):
    return d.execute(
        f"select count(*),count(distinct(plan_id,county,code)),count(distinct(plan_id,county)) from {table}"
    ).fetchone()


def audit(d, key, info, previous, meta, out):
    state = key[:2]
    report = load_panel(d, key, info)
    d.execute(
        "drop table overlap_candidates;drop table needed;drop table alternatives;drop table decisions;drop table safe"
    )
    network = info["network"]
    paths = [x / state / "participation.parquet" for x in (BASE, SOURCE)]
    for path, sha, name in zip(
        paths,
        [meta[0]["sha256"], meta[1]["sha256"]],
        ["prior", "retained"],
        strict=True,
    ):
        require(hashfile(path) == sha, "Panel drift")
        d.execute(
            f"create temp table {name} as from read_parquet(?) where network=? and source_sha=? and disclosure_level='product'",
            [str(path), network, previous["digest"]],
        )
    before = count(d, "prior")
    after = count(d, "retained")
    require(
        (before[0], after[0]) == (previous["prior"], previous["retained"]),
        "Previous scope drift",
    )
    d.execute("create temp table keepers as from prior limit 0")
    project(d, network, previous["digest"], enforce_role=False)
    d.fetchall()
    pre = count(d, "keepers")
    if key == "TX-sites":
        require(
            hashfile(TX)
            == "7790a7a65e1e935b6e48839715f03c73706f7a2bc11757c787525ef1f50b3f2a",
            "TX drift",
        )
        d.execute(
            "create temp table independent as from read_parquet(?) where network=?",
            [str(TX), network],
        )
        d.execute("delete from keepers")
        project(d, network, previous["digest"], True, enforce_role=False)
    require(
        not d.execute("(from retained except all from keepers) limit 1").fetchone(),
        "Lost reviewed link",
    )
    d.execute("create temp table delta as from keepers except all from retained")
    d.execute("create temp table eligible(code varchar,role varchar,pos varchar)")
    rules = [
        (code, role, pos)
        for (code,) in d.execute("select distinct code from prior").fetchall()
        for role, mod, places in wa.rules("CPT" if code.isdigit() else "HCPCS", code)
        if not mod
        for pos in places
    ]
    if rules:
        d.executemany("insert into eligible values(?,?,?)", rules)
    d.execute("""create temp table useful as select distinct * exclude(pos) from
      (select *,unnest(string_split(service_codes,',')) pos from delta)
      semi join eligible using(code,role,pos)""")
    # One row per evidence identity, original place list and setting. Raw rate
    # groups, dates, arrangements and billing aliases stay in pinned source files.
    d.execute("""create temp view observations as select *,
        case when unknown_amounts is not null and not agrees then 'uncertain rate applicability'
             when amounts is null then 'no matching terms'
             when len(amounts)>1 then 'multiple amounts'
             when not agrees then 'amount mismatch or unusable'
             when displayable then 'unique display'
             else 'identity scoped only' end reason
        from place_decisions""")
    files = {}
    for name in ("observations", "delta", "useful"):
        dst = out / (key + "-" + name + ".parquet")
        d.execute(f"copy {name} to ? (format parquet,compression zstd)", [str(dst)])
        files[dst.name] = hashfile(dst)
    flow = d.execute("""with per_link as (
      select plan_id,county,provider,city,role,code,cents,original_places,
         bool_or(amounts is null) missing,bool_or(len(amounts)>1) multiple,
         bool_or(shared_label) shared_label,bool_or(different_prices) different_prices,
         bool_or(not agrees) disputed,bool_or(displayable) some_clear,bool_and(displayable) all_clear
      from observations group by all)
      select missing,multiple,shared_label,different_prices,disputed,some_clear,all_clear,count(*)
      from per_link group by all order by all""")
    waterfall = [
        dict(zip([c[0] for c in flow.description], r)) for r in flow.fetchall()
    ]
    return {
        "network": network,
        "source": previous["digest"],
        "evidence": info,
        "before": before,
        "old": after,
        "pre_independent": pre,
        "corrected": count(d, "keepers"),
        "delta": count(d, "delta"),
        "role_compatible_delta": count(d, "useful"),
        "combined": count(d, "(from retained union all from useful)"),
        "waterfall": waterfall,
        "files": files,
        "identity_stats": report,
    }


def main():
    panels, states = reviewed()
    m = manifest()
    output = {}
    with reservation(1500000000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="pos-recovery-",
                dir=data_directory(root / "reports/national-coordination/integration"),
            )
        )
        print(out, flush=True)
        for key in ["TX-sites", *sorted(set(panels) - {"TX-sites"})]:
            with duckdb.connect(
                config={
                    "threads": 1,
                    "memory_limit": "2800MB",
                    "max_temp_directory_size": "0GB",
                }
            ) as d:
                result = audit(
                    d,
                    key,
                    m["regional_reviews"][key],
                    panels[key],
                    (m["states"][key[:2]], states[key[:2]]),
                    out,
                )
            output[key] = result
            (out / (key + ".json")).write_text(json.dumps(result, indent=2))
            print(
                key,
                result["pre_independent"],
                result["delta"],
                result["role_compatible_delta"],
                flush=True,
            )
        (out / "summary.json").write_text(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
