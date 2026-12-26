"""Reconcile every overlapping professional rate before matching to a compact price."""

import json
from pathlib import Path

import duckdb

from scripts.marketplace_ambetter_ky_expand import panel_label
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

BASE = ROOT / "staging/national-coverage/participation-jp4qqtba"
PIN = "91b67560409a9572be59532b11b623d0d55674f14f5d28b2acc06878427989fd"


def screen(d):
    """Reconcile within one pinned product, separately for each explicit POS.

    Preserve the source list and all competing amounts. The compact projection
    cannot distinguish same-name billing entities, so retain those separately
    in place_decisions even when they cannot enter the display table.
    """
    d.execute("""create or replace temp table overlap_candidates as
        select distinct plan_id,county,i.provider,i.city,role,code,cents,
          service_codes original_places,org,npi
        from evidence join identities i using(county,provider_id)""")
    d.execute("""create or replace temp table needed as
        select distinct npi,org,code,cents,trim(unnest(string_split(coalesce(original_places,''),','))) pos
        from overlap_candidates""")
    # Missing qualifiers can cast doubt on uniqueness only in overlapping places.
    # They cannot supply affirmative evidence for a current unmodified rate.
    d.execute("""create or replace temp view scoped_rate_terms as
        with parsed as (
          select *,try_strptime(expiration_date,['%m/%d/%Y','%Y-%m-%d'])::date expiry_day,
            list_transform(string_split(service_codes,','), lambda x: trim(x)) places
          from rates
        )
        select *,
          coalesce(regexp_full_match(service_codes,' *[0-9]{2} *(, *[0-9]{2} *)*')
            and not list_contains(places,'00'), false) explicit_pos,
          case when expiry_day < date '2027-01-01' then 'historical'
               when expiry_day is null then 'unknown' else 'in window' end expiry_scope,
          (setting in ('both','outpatient') and modifiers='' and expiry_day>=date '2027-01-01')
             is true qualified
        from parsed""")
    d.execute("""create or replace temp table alternatives as
        with providers_on_panel as (
           select distinct npi,'t'||replace(tin,'-','') org,provider_group_id
           from providers semi join (select distinct npi from needed) using(npi)
           semi join labels using(provider_group_id) where tin_type='ein'),
        offers as (
           select rate_group_id,billing_code code,negotiated_rate,places,explicit_pos,
              explicit_pos and qualified confirmed_scope
           from scoped_rate_terms where billing_class='professional' and negotiated_type='negotiated'
             and negotiation_arrangement='ffs' and setting is distinct from 'inpatient'
             and (modifiers is null or trim(modifiers)='') and billing_code_type in ('HCPCS','CPT')
             and expiry_scope!='historical')
        select n.npi,n.org,n.code,n.pos,n.cents,
          list(distinct negotiated_rate order by negotiated_rate) filter(where r.confirmed_scope) amounts,
          list(distinct negotiated_rate order by negotiated_rate) filter(where not r.confirmed_scope) unknown_amounts,
          bool_or(r.confirmed_scope) and
          bool_and(coalesce(isfinite(negotiated_rate) and negotiated_rate>0
                   and abs(negotiated_rate*100-n.cents)<0.000001,false)) agrees
        from needed n join providers_on_panel p using(npi,org)
        join rate_providers l using(provider_group_id) join offers r using(rate_group_id,code)
        where n.pos<>'' and (not r.explicit_pos or list_contains(r.places,n.pos))
        group by all""")
    d.execute("""create or replace temp table place_decisions as
        with expanded as (
          select *,trim(unnest(string_split(coalesce(original_places,''),','))) pos from overlap_candidates
        ), scoped as (
          select e.*,a.amounts,a.unknown_amounts,coalesce(a.agrees,false) agrees
          from expanded e left join alternatives a using(npi,org,code,pos,cents)
        ), collisions as (
          select plan_id,county,provider,city,role,code,pos,
             count(distinct org)>1 shared_label,count(distinct cents)>1 different_prices,
             not bool_and(agrees) unresolved
          from scoped group by all
        )
        select *,agrees and not(shared_label or different_prices or unresolved) displayable
        from scoped join collisions using(plan_id,county,provider,city,role,code,pos)""")
    d.execute("""create or replace temp table decisions as
        select plan_id,county,provider,city,role,code,cents,org,npi,original_places,
           string_agg(pos,',' order by list_position(string_split(original_places,','),pos))
               filter(where displayable) service_codes,
           bool_or(displayable) agrees, not bool_and(agrees) disputed
        from (select distinct * exclude(amounts,unknown_amounts) from place_decisions)
        group by all""")
    d.execute("""create or replace temp table safe_mapping as
        select distinct plan_id,county,provider,city,role,code,cents,original_places,service_codes
        from decisions where agrees""")
    d.execute("""create or replace temp table safe as
        select distinct * exclude(original_places) from safe_mapping""")
    return d.execute("""select (select count(*) from overlap_candidates) rows_before,
        countif(disputed) disputed,
        count(distinct (plan_id,county,code)) before_units,
        (select count(*) from safe) after_links,
        (select count(distinct (plan_id,county,code)) from safe) after_units,
        (select count(distinct (plan_id,county)) from safe) after_pairs
        from decisions""").fetchall()[0]


def project(d, network, digest, independent=False, *, enforce_role=True):
    """Apply independent holds to original rows before narrowing their POS."""
    source = (
        """from prior where network=? and source_sha=? and disclosure_level='product'"""
    )
    if independent:
        source += " intersect all from independent where network='5862a5665da239ecc750'"
    mapping = "safe_mapping"
    if enforce_role:
        # An original multi-place row passed the clinical gate if ANY POS
        # qualified. Re-check the surviving subset before exporting it.
        from scripts.broad_roster import wa

        rules = [
            (code, role, pos)
            for (code,) in d.execute(
                "select distinct code from safe_mapping"
            ).fetchall()
            for role, modifier, places in wa.rules(
                "CPT" if code.isdigit() else "HCPCS", code
            )
            if not modifier
            for pos in places
        ]
        d.execute(
            "create or replace temp table role_pos(code varchar, role varchar, pos varchar)"
        )
        if rules:
            d.executemany("insert into role_pos values(?,?,?)", rules)
        mapping = """(select s.* from safe_mapping s where exists
          (select 1 from role_pos r where s.role=r.role and s.code=r.code
            and list_contains(string_split(s.service_codes,','),r.pos)))"""
    d.execute(
        f"""insert into keepers
        select distinct p.* replace(m.service_codes as service_codes)
        from ({source}) p join {mapping} m
        using(plan_id,county,provider,city,role,code,cents)
        where p.service_codes=m.original_places""",
        [network, digest],
    )


def load_panel(d, k, info):
    folder = Path(info["folder"])
    meta = folder / "evidence.json"
    e = json.loads(meta.read_bytes())
    src = Path(e["source"])
    proof = json.loads((src / "evidence.json").read_bytes())
    require(
        hashfile(meta) == info["sha256"] and e["sha256"] == proof["inputs"]["digest"],
        "Evidence mismatch",
    )
    for name, table in (("evidence", "evidence"), ("identity_map", "identities")):
        path = folder / (name + ".parquet")
        require(hashfile(path) == e["files"][path.name], "Panel changed")
        d.read_parquet(str(path)).create_view(table, replace=True)
    for name in ("rates", "rate_providers", "providers", "groups"):
        path = src / (name + (".json" if name == "groups" else ".parquet"))
        require(hashfile(path) == proof["hashes"][path.name], "Changed rates")
        if name == "groups":
            label = panel_label(k.removesuffix("-sites").removesuffix("-dac"))
            ids = [
                int(gid)
                for gid, names in json.loads(path.read_bytes()).items()
                if label in names
            ]
            require(ids, "No matching panel")
            d.execute(
                "create or replace temp table labels as select unnest(?::bigint[]) provider_group_id",
                [ids],
            )
        else:
            d.read_parquet(str(path)).create_view(name, replace=True)
    return screen(d)


def manifest():
    path = BASE / "manifest.json"
    require(hashfile(path) == PIN, "Participation manifest drift")
    return json.loads(path.read_bytes())


def build():
    import shutil
    import tempfile

    from scripts.wa_storage import data_directory, reservation

    m = manifest()
    reviews = {}
    with (
        reservation(500_000_000) as root,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "2GB",
                "max_temp_directory_size": "0GB",
            }
        ) as d,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="participation-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        for state, meta in m["states"].items():
            old = BASE / state / "participation.parquet"
            dst = data_directory(out / state) / old.name
            require(hashfile(old) == meta["sha256"], "Changed parent")
            panels = {
                k: v
                for k, v in m["regional_reviews"].items()
                if k[:2] == state and Path(v["folder"]).name.startswith("ambetter-")
            }
            if not panels and state != "KY":
                shutil.copyfile(old, dst)
                continue
            d.read_parquet(str(old)).create_view("prior", replace=True)
            if state == "KY":
                ky = (
                    BASE.parent
                    / "ambetter-ky-recheck-hog5cxlv/KY/participation.parquet"
                )
                require(
                    hashfile(ky)
                    == "9d0059593910bbe6e7ac304e81b901d7ccca898e48fd5e56be86cf95aba4aaee",
                    "KY correction drift",
                )
                shutil.copyfile(ky, dst)
                require(
                    not d.execute(
                        "(from read_parquet(?) except all from prior) limit 1",
                        [str(dst)],
                    ).fetchall(),
                    "KY expansion",
                )
                reviews["KY"] = {"network": "72001:KYN001:2027", "proof": str(ky)}
            else:
                d.execute("create or replace temp table keepers as from prior limit 0")
                for key, info in panels.items():
                    audit = load_panel(d, key, info)
                    network = info["network"]
                    digest = json.loads(
                        (Path(info["folder"]) / "evidence.json").read_bytes()
                    )["sha256"]
                    if key == "TX-sites":
                        tx = (
                            BASE.parent
                            / "ambetter-tx-recheck-iyo95sqs/TX/participation.parquet"
                        )
                        require(
                            hashfile(tx)
                            == "7790a7a65e1e935b6e48839715f03c73706f7a2bc11757c787525ef1f50b3f2a",
                            "TX correction drift",
                        )
                        d.read_parquet(str(tx)).create_view("independent")
                    project(d, network, digest, key == "TX-sites")
                    before = d.execute(
                        "select count(*),countif(source_sha<>?) from prior where network=? and disclosure_level='product'",
                        [digest, network],
                    ).fetchall()[0]
                    after = d.execute(
                        "select count(*) from keepers where network=?", [network]
                    ).fetchall()[0][0]
                    require(
                        before[1] == 0 and 0 < after <= before[0],
                        "Invalid subset " + key,
                    )
                    reviews[key] = {
                        "network": network,
                        "digest": digest,
                        "prior": before[0],
                        "retained": after,
                        "disputed_identity_rows": audit[1],
                    }
                    print(key, before, after, flush=True)
                d.execute(
                    """copy (from prior where disclosure_level<>'product' or network not in (select distinct network from keepers)
                    union all from keepers) to ? (format parquet, compression zstd)""",
                    [str(dst)],
                )
            stats = d.execute(
                """select disclosure_level,billing_class,basis,count(*) price_links,count(distinct plan_id) plans,
                count(distinct(plan_id,county)) offerings,count(distinct(plan_id,county,code)) services
                from read_parquet(?) group by all order by all""",
                [str(dst)],
            )
            fields = [c[0] for c in stats.description]
            meta.update(
                sha256=hashfile(dst),
                stats=[dict(zip(fields, row)) for row in stats.fetchall()],
            )
        require(len(reviews) == 28, "Incomplete review")
        m.update(overlap_review=reviews, parent_sha=PIN)
        path = out / "manifest.json"
        path.write_text(json.dumps(m, indent=2) + "\n")
        print(out, hashfile(path))


SCREENED = "c0819562893546a783aeff0f106a0601162a0a9dea648d1da310179826eb3150"


APPROVED = {
    "1bc148317a812c8abc0d7896eaf41841260de1a5d7667152861900d936721c69",
    "9ae2a2674008f892ec292057ddaf86153544c4c0f87d40317b37426208b32206",
    SCREENED,
    "71c9c6864680d525e75aeaf180ac447c14ad4e30c989b4fec5b5d49c0c585d8b",
}


def parent(path):
    """Replay original route proofs in full before restricting their results."""
    if path is None:
        return path
    sha = hashfile(path / "manifest.json")
    require(sha != PIN, "Unscreened Ambetter participation. Use the reviewed subset.")
    if sha in APPROVED:
        manifest()
        return BASE
    require(
        "overlap_review" not in json.loads((path / "manifest.json").read_bytes()),
        "Unpinned correction",
    )
    return path


def apply(db, path):
    with db:
        db.execute("drop table if exists rate_overlap_hold")
        if path is None or hashfile(path / "manifest.json") not in APPROVED:
            return
        m = json.loads((path / "manifest.json").read_bytes())
        from scripts.marketplace_floridablue_overlap import audit

        audit(Path(m["florida_review"]))
        networks = [
            (key[:2], info["network"]) for key, info in m["overlap_review"].items()
        ]
        db.execute(
            "create temp table reviewed_panel(state,network,primary key(state,network)) without rowid"
        )
        db.executemany("insert into reviewed_panel values(?,?)", networks)
        # The frozen aggregates have no row-level attribution. Remove them from
        # the live baseline, preserving original counts for an independent audit.
        db.execute("""create table rate_overlap_hold(state,plan_id,county,network,services,negotiated,scoped,
            primary key(state,plan_id,county)) without rowid""")
        db.execute("""insert into rate_overlap_hold select state,plan,county,network,services,negotiated,scoped
            from offering join reviewed_panel using(state,network)""")
        require(
            not db.execute(
                "select 1 from verified_unit join reviewed_panel using(state,network) limit 1"
            ).fetchone(),
            "Direct overlap",
        )
        db.execute(
            "update offering set services=0,negotiated=0,scoped=0 where (state,network) in reviewed_panel"
        )
        db.execute(
            "update official_supply set choices=0 where (state,plan,county) in (select state,plan_id,county from rate_overlap_hold)"
        )
        db.execute(
            "create temp table prior_units as select * from product_unit join reviewed_panel using(state,network)"
        )
        for table in ("product_unit", "product_component"):
            db.execute(f"delete from {table} where (state,network) in reviewed_panel")
        with duckdb.connect(
            config={
                "threads": 1,
                "max_temp_directory_size": "0GB",
                "memory_limit": "1500MB",
            }
        ) as d:
            files = []
            for state, info in m["states"].items():
                file = path / state / "participation.parquet"
                require(hashfile(file) == info["sha256"], "Reviewed file changed")
                files.append(str(file))
            d.read_parquet(files).create_view("links")
            if "fee_blocks" in m:
                from scripts.marketplace_fee_subset import reconcile

                reconcile(db, d)
            d.execute("create table panels(state varchar,network varchar)")
            d.executemany("insert into panels values (?,?)", networks)
            db.executemany(
                "insert into product_unit values(?,?,?,?,?,?,?,?,?,?)",
                d.execute("""select state,county,plan_id,network,code,basis,source_sha,
                  count(*),min(snapshot)::varchar,min(directory_date)::varchar from links semi join panels using(state,network)
                  where disclosure_level='product' and year=2027 group by all""").fetchall(),
            )
            db.executemany(
                "insert into product_component values(?,?,?,?,?,?,?,?,?)",
                d.execute("""select state,county,plan_id,network,code,billing_class,basis,count(*),1
                    from links semi join panels using(state,network)
                    where disclosure_level='product' and year=2027 group by all""").fetchall(),
            )
        require(
            not db.execute("""select 1 from product_unit u join reviewed_panel using(state,network)
            left join prior_units p using(state,county,plan,network,code,basis,sha)
            where p.plan is null or u.price_links>p.price_links limit 1""").fetchone(),
            "Unvalidated replacement",
        )
        db.execute("replace into imported values('participation',?)", (str(path),))


if __name__ == "__main__":
    build()
