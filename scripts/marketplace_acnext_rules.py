"""Validate issuer tier families for exact 2027 standard designs. No drug file reads."""

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from urllib.parse import urljoin

import duckdb

from scripts.national_verify import require
from scripts.wa_storage import ROOT

EVIDENCE = (
    ROOT
    / "reports/national-coordination/discovery/acnext-59-v1-u4sz1_9k/tiers-seven.json"
)
PIN = "d3eabf13c0429fafe1d56e0656a782ceeb5fea153d18fb86e43c94c42989bfc4"
FED = ROOT / "staging/national-coverage/federal-individual-ll0xul8d"
FOUR = {"GENERIC", "PREFERRED-BRAND", "NON-PREFERRED-BRAND", "SPECIALTY"}
SIX = FOUR | {"NON-PREFERRED-GENERIC", "NON-PREFERRED-SPECIALTY"}
CHANNELS = {False: "1-MONTH-IN-RETAIL", True: "3-MONTH-IN-MAIL"}
SCOPE = (
    "2027 standard (-01) plan metadata only. Tier counts and channels come from issuer plan files. "
    "Member page evidence includes bounded captures. Summary links match retained design records. PDF contents have not been checked. "
    "Both drug-file families list the same plans. No drug, restriction, pharmacy, CSR or price claim."
)


def read(path, pin):
    with path.open("rb") as stream:
        data = stream.read(100_001)
    require(
        len(data) <= 100_000 and hashlib.sha256(data).hexdigest() == pin,
        "ACNEXT metadata drift",
    )
    return json.loads(data)


def title(name):
    return re.sub(r" *\+ *", "+", " ".join(name.split()))


def tier_labels(row):
    signature = bool(re.search(r"\bSignature\b", row["marketing_name"]))
    require(
        signature == ("-signature-" in row["summary_url"]), "SBC design disagreement"
    )
    labels = FOUR if signature else SIX
    remaining = {(tier, mail) for tier in labels for mail in CHANNELS}
    for line in row["formulary"]:
        mail = line["mail_order"]
        key = line["drug_tier"], mail
        require(
            type(mail) is bool
            and key in remaining
            and [item["pharmacy_type"] for item in line["cost_sharing"]]
            == [CHANNELS[mail]],
            "Unexpected tier or channel",
        )
        remaining.remove(key)
    require(not remaining, "Missing pharmacy tier or channel")
    return sorted(labels)


def standard(pid, issuer, design, raw, catalog):
    variant, terms_sha, sbc, formulary = design
    terms = json.loads(raw)
    require(
        issuer["plan_id"] == pid
        and issuer["plan_id_type"] == "HIOS-PLAN-ID"
        and 2027 in issuer["years"]
        and all(type(y) is int for y in issuer["years"])
        and "Off-Marketplace" not in issuer["marketing_name"]
        and title(issuer["marketing_name"]) == title(catalog),
        "Plan identity or title mismatch",
    )
    require(
        variant == pid + "-01" == terms["id"]
        and hashlib.sha256(raw.encode()).hexdigest() == terms_sha
        and sbc == terms["source"] == issuer["summary_url"]
        and "/2027/" in sbc
        and "-on.pdf" in sbc
        and formulary == terms["formulary"] == issuer["formulary_url"],
        "Standard document mismatch",
    )
    return tier_labels(issuer)


def issuer_rows(db, prefix, group):
    state = prefix[5:7]
    base = (
        "https://www.firstchoicenext.com"
        if state == "SC"
        else "https://www.amerihealthcaritasnext.com/" + state.lower()
    )
    require(
        group["rule"] == base + "/members/find-a-provider-or-pharmacy"
        and group["effective"] == "2027-01-01",
        "Rule scope changed",
    )
    [(name, path, url)] = db.execute(
        "select name,path,url from directory_file where kind='plan' and declared_sha=? and reason is null",
        (group["sha256"],),
    ).fetchall()
    require(
        re.fullmatch("plan-[a-f0-9]{16}", name)
        and Path(path) == ROOT / "raw/parity20" / name
        and url == group["url"],
        "Issuer receipt drift",
    )
    ids = {
        r[0]
        for r in db.execute(
            "select plan from directory_lead where name=? and year=2027", (name,)
        )
    }
    market = group["plans"]
    require(
        ids == set(market) | set(group["excluded"])
        and not set(market).intersection(group["excluded"]),
        "Issuer scope drift",
    )
    matched = {}
    for row in read(Path(path), group["sha256"]):
        if 2027 not in row["years"]:
            continue
        pid = row["plan_id"]
        require(
            pid in ids
            and re.fullmatch(prefix + "[0-9]{4}", pid)
            and row["plan_id_type"] == "HIOS-PLAN-ID",
            "Issuer identity drift",
        )
        ids.remove(pid)
        if "Off-Marketplace" in row["marketing_name"]:
            require(pid in group["excluded"], "Off-marketplace conflict")
            continue
        matched[pid] = row
    require(not ids and matched.keys() == market.keys(), "Issuer coverage drift")
    for n in ("4", "6"):
        src = group["drug_metadata"][n]
        require(
            src["ids"] == sorted([*market, *group["rx_only_held"]])
            and src["url"].endswith(f"formulary-{n}T-2026-2027-sep.json"),
            "Unexpected drug-file overlap",
        )
        actual = db.execute(
            """select l.plan from directory_file f join directory_lead l using(name)
            where f.name=? and f.kind='rx' and f.url=? and f.declared_sha=? and f.reason is null and l.year=2027 order by l.plan""",
            (src["file"], src["url"], src["declared_sha"]),
        ).fetchall()
        require([r[0] for r in actual] == src["ids"], "Drug metadata mismatch")
    return matched


def verify(db, q, prefix, group):
    st = prefix[5:7]
    matched = issuer_rows(db, prefix, group)
    expected = {
        (pid, c) for pid, item in group["plans"].items() for c in item["counties"]
    }
    active = [
        tuple(r)
        for r in db.execute(
            "select plan,county from canonical_offering where state=? and plan glob ?",
            (st, prefix + "*"),
        )
    ]
    require(
        set(active) == expected and len(active) == len(expected), "Listing scope drift"
    )
    [(manifest,)] = db.execute(
        "select distinct manifest from library_design where state=? and plan glob ?",
        (st, prefix + "*"),
    ).fetchall()
    require(
        hashlib.sha256((FED / st / "manifest.json").read_bytes()).hexdigest()
        == manifest,
        "Federal manifest mismatch",
    )
    file = FED / st / st / "individual.parquet"
    require(
        file.stat().st_size <= 3_000_000
        and hashlib.sha256(file.read_bytes()).hexdigest()
        == json.loads((FED / st / "manifest.json").read_bytes())["individual"][st],
        "Federal plan file drift",
    )
    designs = {
        pid: fields
        for pid, *fields in db.execute(
            "select plan,variant,terms_sha,sbc,formulary from library_design where state=? and plan glob ?",
            (st, prefix + "*"),
        )
    }
    require(designs.keys() == matched.keys(), "Federal design roster")
    rows = q.execute(
        """select plan_id,county,name,standard_terms,count(*),count(distinct age_band)
    from read_parquet(?) where state=? and year=2027 and starts_with(plan_id,?) group by all""",
        [str(FED / st / st / "individual.parquet"), st, prefix],
    ).fetchall()
    details = defaultdict(set)
    for pid, county, name, raw, total, ages in rows:
        require(
            (pid, county) in expected and total == ages == 51,
            "County or age scope drift",
        )
        expected.remove((pid, county))
        details[pid].add((name, raw))
    require(not expected, "Missing county")
    out = {}
    for pid, row in matched.items():
        [(catalog, raw)] = details[pid]
        labels = standard(pid, row, designs[pid], raw, catalog)
        info = group["plans"][pid]
        require(
            (
                len(labels),
                row["marketing_name"],
                row["years"],
                row["last_updated_on"],
                row["summary_url"],
                row["formulary_url"],
            )
            == tuple(
                info[k]
                for k in ("tiers", "name", "years", "updated", "sbc", "formulary")
            ),
            "Handoff mismatch",
        )
        out[pid] = {
            "tiers": len(labels),
            "labels": labels,
            "name": catalog,
            "issuer_name": row["marketing_name"],
            "updated": row["last_updated_on"],
            "variant": pid + "-01",
            "sbc": row["summary_url"],
            "formulary": row["formulary_url"],
            "source": group["url"],
            "sha": group["sha256"],
            "issuer_rule": group["rule"],
            "effective": group["effective"],
            "counties": info["counties"],
            "older_record": row["last_updated_on"] < "2026-01-01",
        }
    return out


PAGES = ROOT / "reports/national-coordination/discovery/acnext-rules-v1-ty6zb7t2"
PAGE_PIN = "d83608b95a64b4d87efb6d3e53f0f25756ca3a8ade30083da5e7f2cebf8de794"


def page_evidence(state, page):
    raw = (PAGES / (state + ".html")).read_bytes()
    require(
        page["status"] == 200
        and len(raw) == page["read"]
        and hashlib.sha256(raw).hexdigest() == page["sha256"],
        "Page capture drift",
    )
    lines = raw.decode().splitlines()
    text = " ".join(re.sub("<[^>]*>", "", lines[page["rule_line"] - 1]).split())
    require(
        "If you have a Signature plan, the four-tier formulary applies to you. If you have any other plan, the six-tier formulary applies."
        in text,
        "Tier rule changed",
    )
    for key, n in [("four", 4), ("six", 6), ("update", None)]:
        item = page[key]
        suffix = (
            f"{state}-{n}-tier-formulary-jan-2027.pdf"
            if n
            else "jan-1-2027-formulary-update.pdf"
        )
        links = re.findall('href="([^"]+)"', lines[item["line"] - 1])
        require(
            item["url"] in [urljoin(page["url"], x) for x in links]
            and "/" + suffix in item["url"],
            "Tier document scope",
        )
    return page


def compact(db):
    groups = read(EVIDENCE, PIN)
    plans = {}
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "300MB",
            "temp_directory": "",
            "max_temp_directory_size": "0GB",
        }
    ) as q:
        for prefix, group in groups.items():
            plans.update(verify(db, q, prefix, group))
    pages = {
        k: page_evidence(k, v) for k, v in read(PAGES / "rules.json", PAGE_PIN).items()
    }
    for pid, row in plans.items():
        page = pages[pid[5:7].lower()]
        require(page["url"] == row["issuer_rule"], "Wrong issuer rule")
        row.update(
            member_page_sha=page["sha256"],
            member_page_bounded=page["bounded"],
            captured=page["at"],
            january_reference=page["four" if row["tiers"] == 4 else "six"]["url"],
            update_reference=page["update"]["url"],
        )
    summary = {
        "plans": len(plans),
        "pairs": sum(len(p["counties"]) for p in plans.values()),
        "four_tier": sum(p["tiers"] == 4 for p in plans.values()),
        "four_pairs": sum(
            len(p["counties"]) for p in plans.values() if p["tiers"] == 4
        ),
        "whitespace_only": sum(p["issuer_name"] != p["name"] for p in plans.values()),
        "older_records": sum(p["older_record"] for p in plans.values()),
        "off_marketplace": sum(len(g["excluded"]) for g in groups.values()),
        "metadata_only": sum(len(g["rx_only_held"]) for g in groups.values()),
    }
    require(
        tuple(summary.values()) == (59, 1101, 21, 405, 10, 8, 26, 4),
        "ACNEXT scope drift",
    )
    summary.update(
        six_tier=summary["plans"] - summary["four_tier"],
        six_pairs=summary["pairs"] - summary["four_pairs"],
    )
    return {
        "plans": plans,
        "summary": summary,
        "channels": list(CHANNELS.values()),
        "scope": SCOPE,
        "sha": PIN,
        "member_pin": PAGE_PIN,
    }
