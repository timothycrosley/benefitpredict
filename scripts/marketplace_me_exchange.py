"""Bind retained Maine individual on-exchange contracts only to explicit -01 IDs."""

import json
import re
import subprocess
from pathlib import Path

from scripts.national_release import hashfile
from scripts.national_verify import require

PIN = "b4bd9cf1db65feda36397878f3e6440da9bce788d4619731305a4037221bb2ee"
PLAN_PIN = "354c03606fca0f63d5fc3100f418cd608290ac26e0ad213f4d8ec3d670b293c6"
INDEX_PIN = "02fe89a408605635e709112eea1979deaff541891356970d019f19700de6028e"
ISSUER = "https://www22.elevancehealth.com/cms/PLANS_ME.json"
FORM = "ME_ONHIX_HMO_01-27"
FILING = "URR-48396ME-2027-10"


def inspect_contract(body, code, title, ids):
    pages = [" ".join(page.split()) for page in body.split("\f")]
    found = re.findall(r"\b\d{5}[A-Z]{2}\d{7}-\d\d\b", body)
    require(
        len(ids) == 3
        and all(re.fullmatch(r"48396ME071\d{4}", p) for p in ids)
        and sorted(found) == sorted(p + "-01" for p in ids),
        "Exchange variants changed",
    )
    require(
        len(pages) > 10
        and pages[0].startswith("CERTIFICATE OF COVERAGE " + title + " ")
        and "Off MP Twin" not in body
        and "SCHEDULE OF COST SHARE AND BENEFITS "
        + title
        + " HIOS Plan ID: "
        + " ".join(found)
        in pages[10]
        and pages[10].endswith(FORM + " " + code),
        "Maine EOC identity",
    )
    return found


def audit(db, folder):
    checks = folder / "checks.json"
    plans = folder / "PLANS_ME.json"
    index = folder / "directory-index.json"
    require(
        hashfile(checks) == PIN
        and hashfile(plans) == PLAN_PIN
        and hashfile(index) == INDEX_PIN
        and ISSUER in json.loads(index.read_bytes())["plan_urls"],
        "Maine source drift",
    )
    filings = {
        p: json.loads(detail)
        for p, detail in db.execute(
            "select plan,detail from filing_review where state='ME' and plan like '48396ME%'"
        )
    }
    groups = {}
    for record in json.loads(plans.read_bytes()):
        if 2027 not in record["years"]:
            continue
        pid = record["plan_id"]
        f = filings[pid]
        require(
            record["years"] == [2027]
            and record["plan_id_type"] == "HIOS-PLAN-ID"
            and record["last_updated_on"] == "2026-12-12"
            and f["name"] == record["marketing_name"]
            and f["hios_id"] == pid
            and f["issuer"] == "48396"
            and f["submission"] == FILING,
            "Maine plan mismatch",
        )
        match = re.fullmatch(
            r"http://www\.sbc\.anthem\.com/dps/ccd([A-Z0-9]{4})", record["summary_url"]
        )
        require(match is not None, "Unexpected Maine issuer reference")
        group = groups.setdefault(match[1], set())
        require(pid not in group, "Duplicate 2027 listing")
        group.add(pid)
    docs = {}
    seen = set()
    for row in json.loads(checks.read_bytes()):
        code = row["file"].removesuffix(".pdf")
        require(
            code in groups
            and code not in seen
            and row["file"] == code + ".pdf"
            and row["source"] == "https://eoc.anthem.com/eocdps/" + code + "IND01012027"
            and row["checked"].startswith("2026-12-25T"),
            "Maine EOC source",
        )
        path = folder / row["file"]
        require(
            path.stat().st_size == row["bytes"] and hashfile(path) == row["sha256"],
            "Changed Maine EOC",
        )
        seen.add(code)
        (title,) = {filings[p]["name"] for p in groups[code]}
        body = subprocess.check_output(
            ["pdftotext", "-layout", str(path), "-"], timeout=20
        ).decode()
        variants = inspect_contract(body, code, title, groups[code])
        for vid in variants:
            require(vid not in docs, "Repeated EOC variant")
            docs[vid] = {
                "hios_id": vid[:-3],
                "variant_id": vid,
                "year": 2027,
                "name": title,
                "form": FORM,
                "page": 11,
                "code": code,
                "kind": "EOC",
                "source": row["source"],
                "source_sha": row["sha256"],
                "checked": row["checked"],
                "issuer_url": ISSUER,
                "issuer_sha": PLAN_PIN,
                "filing": FILING,
                "scope": "Issuer document only. No geographic, pricing or benefit assignment.",
            }
    require(
        seen == groups.keys()
        and len(seen) == 8
        and len(docs) == 24
        and {vid[:-3] for vid in docs} == filings.keys(),
        "Maine exchange document scope",
    )
    return docs


def apply(db, folder):
    if folder is None:
        old = db.execute(
            "select version from imported where name='me_exchange'"
        ).fetchone()
        if not old:
            return
        folder = old[0]
    docs = audit(db, Path(folder))
    with db:
        db.execute(
            "create table if not exists plan_document(variant primary key,plan,detail)"
        )
        db.execute("insert or ignore into source values(?,?)", (ISSUER, PLAN_PIN))
        for vid, r in docs.items():
            pid = vid[:-3]
            db.execute(
                "insert or ignore into plan_document values(?,?,?)",
                (vid, pid, json.dumps(r)),
            )
            p, detail = db.execute(
                "select plan,detail from plan_document where variant=?", (vid,)
            ).fetchone()
            require(p == pid and json.loads(detail) == r, "Conflicting Maine document")
            found = db.execute(
                "select url,status from official_resource where plan=? and kind='EOC' and label=?",
                (pid, vid),
            ).fetchall()
            require(
                not found or found == [(r["source"], "issuer document")],
                "Conflicting Maine EOC link",
            )
            if not found:
                db.execute(
                    "insert into official_resource values(?,'EOC',?,?,'issuer document')",
                    (pid, vid, r["source"]),
                )
            db.execute(
                "insert or ignore into source values(?,?)",
                (r["source"], r["source_sha"]),
            )
            db.execute(
                "insert or ignore into contribution values('document_binding',?,'discovery',?)",
                (vid, PIN),
            )
        db.execute("replace into imported values('me_exchange',?)", (str(folder),))
