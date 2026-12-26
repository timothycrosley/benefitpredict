"""Declarative loader for marketplace holds, route allowlists, and supplements."""

import hashlib
import json
from pathlib import Path

DEFAULT_RULES_PATH = Path(__file__).with_name("marketplace_rules.json")


def load_rules(path=None):
    target = Path(path) if path else DEFAULT_RULES_PATH
    raw = target.read_bytes()
    data = json.loads(raw)
    if data.get("schema_version") != 1:
        raise ValueError(
            f"Unsupported marketplace_rules schema: {data.get('schema_version')}"
        )
    data["sha256"] = hashlib.sha256(raw).hexdigest()
    return data


def apply_holds(db, rules):
    """Materialize declarative holds into declared_hold without duplicating per-issuer code."""
    db.execute("""
        create table if not exists declared_hold(
            rule_id text,
            scope text,
            state text,
            issuer text,
            plan text,
            network text,
            source_sha text,
            index_sha text,
            reason text,
            next_action text,
            primary key(rule_id, plan, network)
        ) without rowid
    """)
    db.execute("delete from declared_hold")
    inserted = 0
    for rule in rules.get("holds") or []:
        rule_id = str(rule["id"])
        scope = str(rule.get("scope") or "network")
        state = str(rule.get("state") or "")
        issuer = str(rule.get("issuer") or "")
        plans = rule.get("plans") or ([rule["plan"]] if rule.get("plan") else [""])
        networks = rule.get("networks") or (
            [rule["network"]] if rule.get("network") else [""]
        )
        source_sha = str(rule.get("source_sha") or "")
        index_sha = str(rule.get("index_sha") or "")
        reason = str(rule.get("reason") or "")
        next_action = str(rule.get("next_action") or reason)
        for plan in plans:
            for network in networks:
                db.execute(
                    "insert or replace into declared_hold values(?,?,?,?,?,?,?,?,?,?)",
                    (
                        rule_id,
                        scope,
                        state,
                        issuer,
                        str(plan),
                        str(network),
                        source_sha,
                        index_sha,
                        reason,
                        next_action,
                    ),
                )
                inserted += 1
    return inserted


def allowed(rule, state, issuer, plan, network, regional, supplied, imported):
    if state not in rule.get("states", [rule.get("state")]):
        return False
    if issuer != rule.get("issuer", issuer) or plan in rule.get("exclude_plans", []):
        return False
    if not plan.startswith(rule.get("plan_prefix", "")):
        return False
    networks = rule.get("issuer_networks", {}).get(issuer, [])
    if "network" in rule:
        networks = [rule["network"]]
    if "network_template" in rule:
        networks = [rule["network_template"].format(issuer=issuer, state=state)]
    return (
        network in networks
        and (not rule.get("require_regional_verified") or regional)
        and (not rule.get("require_supply_route") or supplied)
        and ("require_imported" not in rule or rule["require_imported"] in imported)
    )


def validate_products(db, rules):
    """A configuration can further restrict, never relax, the reviewed SQL gates."""
    imported = {r[0] for r in db.execute("select name from imported")}
    rows = db.execute("""
        with units as (select distinct state,county,plan,network,sha from product_unit)
        select distinct v.state,o.issuer,v.plan,v.network,
            exists(select 1 from regional_verified g where g.plan=v.plan and g.county=v.county
                   and g.network=v.network and g.sha=v.sha),
            exists(select 1 from supply_route r where r.plan=v.plan and r.county=v.county
                   and r.network=v.network and r.sha=v.sha)
        from units v join offering o using(state,county,plan,network)
        where o.basis='inferred product match'""")
    for row in rows:
        if not any(
            allowed(rule, *row, imported) for rule in rules["product_route_allowlist"]
        ):
            raise ValueError(f"Unapproved product route {row[:4]}")


def apply_backlog_holds(db):
    """Apply declared_hold next_action overrides onto next_review."""
    if not db.execute(
        "select 1 from sqlite_master where type='table' and name='declared_hold'"
    ).fetchone():
        return 0
    # next_review is aggregated by issuer and network. Never widen a
    # narrower plan/source instruction to the entire network.
    cols = {row[1] for row in db.execute("pragma table_info(next_review)")}
    issuer_check = (
        "and (h.issuer='' or h.issuer=next_review.issuer)" if "issuer" in cols else ""
    )
    cur = db.execute(f"""
        update next_review
        set next_action = (
            select h.next_action from declared_hold h
            where h.network != '' and h.network = next_review.network
              and (h.state = '' or h.state = next_review.state)
              and h.scope='network' and h.plan='' and h.source_sha='' and h.index_sha=''
              {issuer_check}
            limit 1
        )
        where exists (
            select 1 from declared_hold h
            where h.network != '' and h.network = next_review.network
              and (h.state = '' or h.state = next_review.state)
              and h.scope='network' and h.plan='' and h.source_sha='' and h.index_sha=''
              {issuer_check}
        )
    """)
    return cur.rowcount


def apply_registry(db, path=None):
    """Load and apply declarative holds and enabled supplements."""
    rules = load_rules(path)
    if any(spec.get("enabled", True) for spec in rules.get("supplements", [])):
        raise ValueError("Use explicitly reviewed supplement importers")
    if db.execute("select 1 from sqlite_master where name='product_unit'").fetchone():
        validate_products(db, rules)
    with db:
        holds_applied = apply_holds(db, rules)
        if rules.get("sha256"):
            db.execute(
                "replace into imported values('rules_registry', ?)",
                (rules["sha256"],),
            )
    supplements_applied = []
    return {
        "rules_sha256": rules.get("sha256"),
        "holds_applied": holds_applied,
        "supplements_applied": supplements_applied,
    }
