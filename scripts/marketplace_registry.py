"""Declarative loader for marketplace holds, route allowlists, and supplements."""

import hashlib
import importlib
import json
from pathlib import Path

DEFAULT_RULES_PATH = Path(__file__).with_name("marketplace_rules.json")


def load_rules(path=None):
    target = Path(path) if path else DEFAULT_RULES_PATH
    if not target.is_file():
        return {
            "schema_version": 1,
            "holds": [],
            "product_route_allowlist": [],
            "supplements": [],
            "sha256": None,
        }
    raw = target.read_bytes()
    data = json.loads(raw)
    if data.get("schema_version") != 1:
        raise ValueError(f"Unsupported marketplace_rules schema: {data.get('schema_version')}")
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


def apply_supplements(db, rules):
    """Run any enabled declarative supplement modules listed in the registry."""
    applied = []
    for spec in rules.get("supplements") or []:
        if not spec.get("enabled", True):
            continue
        mod_name = spec["module"]
        fn_name = spec.get("function", "apply")
        mod = importlib.import_module(mod_name)
        fn = getattr(mod, fn_name)
        arg = spec.get("path")
        if arg is not None:
            fn(db, Path(arg))
        else:
            fn(db)
        applied.append(spec.get("id") or mod_name)
    return applied


def apply_backlog_holds(db):
    """Apply declared_hold next_action overrides onto next_review."""
    if not db.execute(
        "select 1 from sqlite_master where type='table' and name='declared_hold'"
    ).fetchone():
        return 0
    cur = db.execute("""
        update next_review
        set next_action = (
            select h.next_action from declared_hold h
            where h.network != '' and h.network = next_review.network
              and (h.state = '' or h.state = next_review.state)
            limit 1
        )
        where exists (
            select 1 from declared_hold h
            where h.network != '' and h.network = next_review.network
              and (h.state = '' or h.state = next_review.state)
        )
    """)
    return cur.rowcount


def apply_registry(db, path=None):
    """Load and apply declarative holds and enabled supplements."""
    rules = load_rules(path)
    with db:
        holds_applied = apply_holds(db, rules)
        if rules.get("sha256"):
            db.execute(
                "replace into imported values('rules_registry', ?)",
                (rules["sha256"],),
            )
    supplements_applied = apply_supplements(db, rules)
    return {
        "rules_sha256": rules.get("sha256"),
        "holds_applied": holds_applied,
        "supplements_applied": supplements_applied,
    }
