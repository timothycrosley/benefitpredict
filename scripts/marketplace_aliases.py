"""Resolve county-specific aliases without transferring rates or document keys."""

import json
from pathlib import Path

from scripts.national_release import hashfile
from scripts.national_verify import require

GA_PIN = "bc0482ceca12140b6b40b50762c96bad8658570455814b9b892b5968bd74f18b"


def refresh(db):
    db.execute(
        "create table if not exists identity_change(state,county,original,plan,issuer,proof,primary key(state,county,original),unique(state,county,plan)) without rowid"
    )
    db.execute("delete from identity_change")
    for state, table, old in [
        ("NJ", "nj_identity", "local_id"),
        ("NV", "nv_identity", "prior_id"),
    ]:
        if db.execute("select 1 from imported where name=?", (table,)).fetchone():
            db.execute(
                f"insert into identity_change select ?,county,{old},hios_id,issuer,evidence from {table} where status='verified'",
                (state,),
            )
    require(
        not db.execute("""select 1 from identity_change a left join offering o on o.state=a.state and o.county=a.county and o.plan=a.original
        where o.plan is null or o.network is not null or o.services!=0 or substr(a.plan,1,7)!=a.issuer||a.state or exists
        (select 1 from offering b where b.plan=a.plan and b.county=a.county) limit 1""").fetchone(),
        "Identity transfer requires fresh evidence",
    )
    db.execute("drop view if exists canonical_offering")
    db.execute("""create view canonical_offering as select o.state,o.county,coalesce(a.plan,o.plan) plan,coalesce(a.issuer,o.issuer) issuer,
         o.carrier,o.network,o.name,o.basis,o.prior,o.services,o.negotiated,o.scoped,o.weight,o.denominator,o.plan original
         from offering o left join identity_change a on o.plan=a.original and o.state=a.state and o.county=a.county""")
    db.execute(
        """insert or ignore into contribution select 'identity_correction',plan||'/'||county,'discovery',original from identity_change"""
    )


def joint(db, folder):
    if not folder:
        prior = db.execute(
            "select version from imported where name='ga_discovery'"
        ).fetchone()
        if not prior:
            return
        folder = Path(prior[0])
    path = folder / "typed.json"
    require(hashfile(path) == GA_PIN, "Georgia handoff changed")
    data = json.loads(path.read_bytes())
    keys = {
        (pid, r["county"], r["code"])
        for pid, p in data["plans"].items()
        if pid != "70893GA0030076"
        for r in data["county_links"]
        if p["network"] == r["network"] and r["county"] in p["fips"]
    }
    require(len(keys) == 12962, "Unexpected Georgia review size")
    accepted = set(
        db.execute(
            "select plan,county,code from product_unit where state='GA' and plan like '70893GA%'"
        )
    )
    db.executemany(
        "insert or ignore into contribution values('product_inferred',?,'discovery',?)",
        [("/".join(k), GA_PIN) for k in keys & accepted],
    )
    db.execute("replace into imported values('ga_discovery',?)", (str(folder),))
