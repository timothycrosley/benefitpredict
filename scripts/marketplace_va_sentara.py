"""Virginia exchange formulary with explicit plan scope and whole-key exclusions."""

import json
import re
from collections import Counter

from scripts.marketplace_discovery import clean
from scripts.marketplace_supply import attempts
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

CACHE = ROOT / "raw/national-coverage/va-sentara-public-h0h44k6r"
LOG = "beae97088efa79a43c3bbca71b8db5f89aed2224e0df504ae50227a6f9f59275"
PUBLIC = "https://www.sentara.com/en/health-plans/vendor/machine-readable-data"
FILE = "https://shc-p-001.sitecorecontenthub.cloud/api/public/content/exchange-formulary-json?v=e443e770"
FLAGS = ("prior_authorization", "step_therapy", "quantity_limit")


def filter_rows(rows, plan_ids):
    # This publisher lists the same plans, tier and rules for each drug. A future
    # plan-specific difference must not be flattened into a common formulary.
    seen = set()
    drugs = {}
    conflicts = {}
    total = 0
    for row in rows:
        rx = row["rxnorm_id"]
        require(
            re.fullmatch(r"[1-9][0-9]*", rx)
            and rx not in seen
            and row["drug_name"].strip(),
            "Duplicate or invalid drug",
        )
        seen.add(rx)
        links = {}
        for p in row["plans"]:
            total += 1
            require(
                p["years"] == [2027]
                and p["plan_id_type"] == "HIOS-PLAN-ID"
                and p["drug_tier"].strip()
                and all(type(p[k]) is bool for k in FLAGS),
                "Sentara plan or restriction format",
            )
            terms = {k: p[k] for k in ("drug_tier", *FLAGS)}
            links.setdefault(p["plan_id"], []).append(terms)
        require(set(links) == set(plan_ids), "Sentara plan set mismatch")
        if any(len(v) != 1 for v in links.values()):
            conflicts[rx] = links
            continue
        common = next(iter(links.values()))[0]
        require(
            all(v == [common] for v in links.values()),
            "Plan-specific drug restrictions",
        )
        drugs[rx] = {"drug_name": row["drug_name"], **common}
    return drugs, {
        "year": 2027,
        "plan_ids": sorted(plan_ids),
        "raw_rows": total,
        "distinct_rxnorm": len(seen),
        "unique_plan_drugs": len(seen) * len(plan_ids),
        "accepted_plan_drugs": len(drugs) * len(plan_ids),
        "conflicts": conflicts,
        "tiers": dict(Counter(d["drug_tier"] for d in drugs.values())),
        "restriction_counts": {k: sum(d[k] for d in drugs.values()) for k in FLAGS},
    }


def receipts():
    path = CACHE / "requests.jsonl"
    require(hashfile(path) == LOG, "Sentara receipt drift")
    return list(map(json.loads, path.read_text().splitlines()))


def formulary():
    logs = {r["file"]: r for r in receipts()}

    def read(filename, url):
        row = logs[filename]
        path = CACHE / filename
        require(
            row["url"] == url
            and row["status"] == 200
            and row["bytes"] == path.stat().st_size
            and hashfile(path) == row["sha256"],
            "Sentara public document mismatch",
        )
        return path.read_bytes()

    landing = read("issuer.html", PUBLIC).decode("utf8")
    require(
        f'href="{FILE}" aria-label="Exchange Formulary (JSON)"' in landing,
        "Exchange link drift",
    )
    rows = json.loads(read("exchange-formulary.json", FILE))
    ids = {p["plan_id"] for p in rows[0]["plans"]}
    require(
        len(ids) == 12 and all(re.fullmatch(r"20507VA141\d{4}", pid) for pid in ids),
        "VA exchange roster mismatch",
    )
    drugs, audit = filter_rows(rows, ids)
    require(
        len(drugs) == 3642
        and audit["raw_rows"] == 43752
        and set(audit["conflicts"]) == {"830795", "848943"}
        and all(
            len(v) == 2 and len({r["drug_tier"] for r in v}) == 2
            for variants in audit["conflicts"].values()
            for v in variants.values()
        ),
        "VA drug conflict drift",
    )
    audit.update(
        source=PUBLIC,
        source_sha=logs["issuer.html"]["sha256"],
        url=clean(FILE),
        sha256=logs["exchange-formulary.json"]["sha256"],
        retrieved=logs["exchange-formulary.json"]["at"],
        scope="2027 exchange formulary only. Verify the exact drug, restrictions and pharmacy before relying on coverage. No drug prices or pharmacy participation inferred.",
    )
    return drugs, audit


def evidence(plans):
    _, audit = formulary()
    matched = {pid for pid, p in plans.items() if p["issuer"] == "20507"}
    require(
        matched == set(audit["plan_ids"]), "Sentara filing and exchange roster differ"
    )
    return {
        pid: {
            "issuer_source": {k: audit[k] for k in ("url", "sha256", "retrieved")},
            "exchange_index": PUBLIC,
            "exchange_index_sha": audit["source_sha"],
            "issuer_scope": "2027 HIOS exchange formulary. Full counties from state issuer filing and preliminary CMS.",
        }
        for pid in matched
    }


def apply(db):
    if not db.execute("select 1 from imported where name='va_remaining'").fetchone():
        return
    drugs, audit = formulary()
    expected = dict(
        db.execute(
            "select plan,count(*) from official_supply where state='VA' and plan like '20507VA%' group by plan"
        )
    )
    require(expected == dict.fromkeys(audit["plan_ids"], 133), "Sentara supply drift")
    with db:
        db.execute(
            "create table if not exists sentara_drug(rxnorm primary key,drug_name,drug_tier,prior_authorization,step_therapy,quantity_limit)"
        )
        db.execute("create table if not exists sentara_audit(sha primary key,detail)")
        db.execute("delete from sentara_drug")
        db.executemany(
            "insert into sentara_drug values(?,?,?,?,?,?)",
            [
                (rx, d["drug_name"], d["drug_tier"], *(d[k] for k in FLAGS))
                for rx, d in drugs.items()
            ],
        )
        db.execute(
            "replace into sentara_audit values(?,?)",
            (audit["sha256"], json.dumps(audit, sort_keys=True)),
        )
        for pid in expected:
            if not db.execute(
                "select 1 from official_resource where plan=? and kind='formulary' and url=?",
                (pid, audit["url"]),
            ).fetchone():
                db.execute(
                    "insert into official_resource values(?,'formulary','Sentara 2027 Exchange',?,'issuer formulary, two conflicting drugs excluded')",
                    (pid, audit["url"]),
                )
        # Headers and prefixes are diagnostics, never substitute partial evidence for a complete file.
        attempts(
            db,
            "va_sentara",
            [
                r
                for r in receipts()
                if r.get("method") != "HEAD" and not r["file"].endswith(".prefix")
            ],
        )
        db.execute("replace into imported values('va_sentara',?)", (LOG,))
