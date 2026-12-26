"""Offline Idaho Select Health plan and coverage document audit. No price inference."""

import hashlib
import json
import sqlite3
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

SOURCE = "https://ebu.intermountainhealthcare.org/shprovider/id_exchange_plans.json"
AV = {"04": "73%", "05": "87%", "06": "94%"}
NETWORKS = ("SLHN", "SAHA", "BrightPath")


def clean(s):
    return " ".join(s.split())


def checked(path, digest):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"Unexpected digest for {path}")
    return raw


def documents(key, name, cache, manifest):
    code, payment, benefits = manifest[key]
    suffix = key[-2:]
    title = name if suffix == "01" else f"{name} - {AV[suffix]} AV"
    result = {"code": code, "title": title}
    for kind, end, digest in (("mps", "GGGG", payment), ("sbc", "SSSS", benefits)):
        raw = checked(cache / f"{code}{kind}.pdf", digest)
        lines = (
            subprocess.check_output(
                ["pdftotext", "-layout", "-f", "1", "-l", "1", "-", "-"], input=raw
            )
            .decode()
            .splitlines()
        )
        header = clean(lines[0])
        if kind == "mps":
            valid = header == f"INDIVIDUAL PAYMENT SUMMARY ID 01/01/2027 {code}"
            actual = clean(lines[1])
        else:
            valid = header.endswith("Coverage Period: 01/01/2027 - 12/31/2027")
            actual = clean(lines[2])
        if not valid or actual != title:
            raise ValueError((key, kind, header, actual, title))
        result[kind] = {
            "url": f"https://selecthealth.org/files/{kind}/{code}_20270101_GGGGGGGG_GGGG_{end}.pdf",
            "sha256": digest,
        }
    return result


def audit(db, cache):
    ((path, digest, retrieved),) = db.execute(
        "select path,declared_sha,retrieved_at from directory_file where url=? and legacy_check='ok'",
        (SOURCE,),
    )
    directory = defaultdict(list)
    for row in json.loads(checked(path, digest)):
        if row["plan_id_type"] == "HIOS-PLAN-ID" and row["years"] == [2027]:
            directory[row["plan_id"]].append(row)
    manifest = json.loads(Path(__file__).with_name("national_select.json").read_text())
    results = {}
    used = set()
    for plan, network, name, submission in db.execute("""
        select distinct c.plan,c.name,f.name,f.submission from current_basket c
        join filing f on f.plan=c.plan and f.state=c.state
        where c.issuer='26002' and c.state='ID' and f.submission like 'URR-26002ID-2027-%'
        order by c.plan
    """):
        if network not in NETWORKS:
            continue
        name = clean(name)
        eligible = [r for r in directory[plan] if clean(r["marketing_name"]) == name]
        if (
            plan in results
            or network not in name.split()
            or not eligible
            or any(r["network"] != [{"network_tier": "PREFERRED"}] for r in eligible)
        ):
            raise ValueError((plan, name, network))
        links = sorted({r["summary_url"] for r in eligible})
        expected = {"01", *AV} if "Silver" in name.split() else {"01"}
        if {k[-2:] for k in manifest if k.startswith(plan + "-")} != expected:
            raise ValueError(f"Variant set differs for {plan}")
        variants = {}
        for suffix in sorted(expected):
            key = f"{plan}-{suffix}"
            doc = documents(key, name, cache, manifest)
            if doc["code"] in used:
                raise ValueError("Repeated coverage code")
            used.add(doc["code"])
            variants[key] = doc
        counties = [
            r[0]
            for r in db.execute(
                "select distinct county from current_basket where plan=? order by county",
                (plan,),
            )
        ]
        results[plan] = {
            "name": name,
            "network": network,
            "filing": submission,
            "counties": counties,
            "publisher_dates": sorted({r["last_updated_on"] for r in eligible}),
            "other_titles_held": sorted(
                {clean(r["marketing_name"]) for r in directory[plan]} - {name}
            ),
            "directory_links_held": links,
            "base_code_in_links": any(
                url.endswith("&id=" + variants[plan + "-01"]["code"]) for url in links
            ),
            "variant_documents": variants,
        }
    expected = {
        r[0]
        for r in db.execute(
            "select distinct plan from current_basket where state='ID' and issuer='26002' and name in (?,?,?)",
            NETWORKS,
        )
    }
    if not expected or set(results) != expected:
        raise ValueError("Missing Idaho filings")
    return {
        "source": SOURCE,
        "sha256": digest,
        "retrieved_at": retrieved,
        "scope": "Directory titles corroborated by filings. Variant links from pinned documents. "
        "Directory links held. No provider, price, network equivalence or county admission.",
        "plans": results,
        "variant_count": len(used),
    }


if __name__ == "__main__":
    with sqlite3.connect(
        Path(sys.argv[1]).resolve().as_uri() + "?immutable=1&mode=ro", uri=True
    ) as database:
        print(json.dumps(audit(database, Path(sys.argv[2])), sort_keys=True))
