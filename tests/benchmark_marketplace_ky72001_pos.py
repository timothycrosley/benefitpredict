"""Independent offline comparison of Kentucky 72001 venue and billing holds.

Run PYTHONPATH=.:src python -B tests/benchmark_marketplace_ky72001_pos.py
No source mutation, patient estimate, participation or coverage credit.
"""

import csv
import hashlib
import json
from collections import Counter, defaultdict
from compression import zstd
from decimal import Decimal

import duckdb
import ijson

from scripts.broad_roster import wa
from scripts.marketplace_ambetter_ranges_tx import (
    KY_BASE,
    KY_BASE_HASH,
    KY_META,
    KY_PIN,
    KY_SHA,
)
from scripts.marketplace_pos_raw import eligible
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, reservation

AFTER = KY_BASE.parents[2] / "ambetter-ky-recheck-hog5cxlv/KY/participation.parquet"
AFTER_SHA = "9d0059593910bbe6e7ac304e81b901d7ccca898e48fd5e56be86cf95aba4aaee"
LOSS = (
    ROOT
    / "reports/national-coordination/integration/filter-review-s3hu3ngr/county-changes.csv"
)
LOSS_SHA = "a94108fd7e49ade7c90ff037ba84f5f052f24befb52c29f76485267f78f5e6df"
FIELDS = "county,provider,city,role,code,cents,service_codes"


def cohort(d):
    meta = KY_META / "evidence.json"
    require(hashfile(meta) == KY_PIN, "KY metadata")
    proof = json.loads(meta.read_bytes())
    require(proof["sha256"] == KY_SHA, "Disclosure changed")
    for name, path, sha in [
        ("prior", KY_BASE, KY_BASE_HASH),
        ("kept", AFTER, AFTER_SHA),
        ("evidence", KY_META / "evidence.parquet", proof["files"]["evidence.parquet"]),
        (
            "ident",
            KY_META / "identity_map.parquet",
            proof["files"]["identity_map.parquet"],
        ),
    ]:
        require(hashfile(path) == sha, "File drift " + name)
        d.read_parquet(str(path)).create_view(name)
    plans = {
        p: cont
        for p, cont in d.sql(
            "select distinct plan_id,continuing from evidence"
        ).fetchall()
    }
    require(
        len(plans) == 22
        and sum(plans.values()) == 16
        and all(p.startswith("72001KY") for p in plans),
        "Plan scope",
    )
    data = {}
    for table in ("prior", "kept"):
        require(
            set(plans)
            == {
                p for (p,) in d.sql(f"select distinct plan_id from {table}").fetchall()
            },
            "Cohort mismatch",
        )
        require(
            d.execute(
                f"""select count(*) from {table} where not coalesce(
            network='72001:KYN001:2027' and state='KY' and year=2027 and source_sha=?
            and billing_class='professional' and setting='outpatient' and basis='negotiated'
            and modifier='' and disclosure_level='product' and snapshot=date '2026-12-02'
            and directory_date=date '2026-12-11' and expiration_date=date '9999-12-31',false)""",
                [KY_SHA],
            ).fetchall()[0]
            == (0,),
            "Scope change",
        )
        rows = d.sql(
            f"select {FIELDS},count(distinct plan_id),count(*) from {table} group by all"
        ).fetchall()
        require(all(row[-2:] == (22, 22) for row in rows), "Heterogeneous plans")
        data[table] = {r[:-2] for r in rows}
    rows = d.sql("""select county,i.provider,i.city,p.role,p.code,p.cents,p.service_codes,p.npi,i.org,p.provider_group_id,
        count(distinct plan_id),count(*) from evidence p join ident i using(county,provider_id,city) group by all""").fetchall()
    require(
        all(row[-2:] == (22, 22) for row in rows)
        and {r[:7] for r in rows} == data["prior"],
        "Evidence mismatch",
    )
    return plans, [r[:-2] for r in rows], data["prior"], data["kept"]


def headers(stream):
    for event in stream:
        yield event
        if event[:2] == ("provider_references", "end_array"):
            return


def replay(rows):
    # Build peer groups before any clinical or place filters. One pass, including
    # other clinicians on the same bill and other bills for the same clinician.
    npis = {str(r[7]) for r in rows}
    orgs = {r[8] for r in rows}
    codes = {r[4] for r in rows}
    members = defaultdict(set)
    rates = defaultdict(list)
    settings = Counter()
    digest = hashlib.sha256()
    path = ROOT / "archive/blobs" / KY_SHA[:2] / (KY_SHA + ".json.zst")
    with zstd.open(path, "rb") as f:

        def chunks():
            for chunk in iter(lambda: f.read(65536), b""):
                digest.update(chunk)
                yield chunk

        events = ijson.parse(ijson.from_iter(chunks()))
        seen = set()
        for g in ijson.items(headers(events), "provider_references.item"):
            gid = g["provider_group_id"]
            require(
                gid not in seen and g["network_name"] == ["Exchange KY"],
                "Network scope",
            )
            seen.add(gid)
            for p in g["provider_groups"]:
                require(p["tin"]["type"] == "ein", "Untyped group")
                org = "t" + p["tin"]["value"].replace("-", "")
                for n in p["npi"]:
                    if org in orgs or str(n) in npis:
                        members[gid].add((str(n), org))
        for item in ijson.items(events, "in_network.item"):
            if (
                item["billing_code_type"] not in ("CPT", "HCPCS")
                or item["billing_code"] not in codes
            ):
                continue
            for rate in item["negotiated_rates"]:
                for p in rate["negotiated_prices"]:
                    if p["billing_class"] != "professional" or p.get(
                        "billing_code_modifier"
                    ):
                        continue
                    settings[p["setting"]] += 1
                    places = p.get("service_code")
                    require(
                        places
                        and all(
                            eligible(p, item, pos, rate) == "active" for pos in places
                        ),
                        "Unresolved raw term",
                    )
                    cents = int(Decimal(p["negotiated_rate"]) * 100)
                    for gid in set(rate["provider_references"]).intersection(members):
                        rates[item["billing_code"], gid].append((tuple(places), cents))
    require(digest.hexdigest() == KY_SHA, "Original disclosure digest mismatch")
    return rates, members, settings


def analyze(rows, prior, kept):
    rates, members, settings = replay(rows)
    npis = {r[7] for r in rows}
    orgs = {r[8] for r in rows}
    exact = defaultdict(set)
    npi_amounts = defaultdict(set)
    bill_amounts = defaultdict(set)
    for (code, gid), terms in rates.items():
        for npi, org in members[gid]:
            for places, cents in terms:
                for pos in places:
                    if npi in npis and org in orgs:
                        exact[code, pos, npi, org].add(cents)
                    if npi in npis:
                        npi_amounts[code, pos, npi].add(cents)
                    if org in orgs:
                        bill_amounts[code, pos, org].add(cents)
    labels = defaultdict(set)
    existing = defaultdict(set)
    evidence = defaultdict(set)
    for r in rows:
        link = r[:7]
        npi, org, gid = r[7:]
        code, cents, raw = link[4:]
        places = tuple(raw.split(","))
        require(
            (npi, org) in members[gid] and (places, cents) in rates[code, gid],
            "Original witness",
        )
        allowed = {
            p
            for role, mod, loc in wa.rules("CPT", code)
            if role == link[3] and not mod
            for p in loc
        }
        require(allowed.intersection(places), "Role mismatch")
        existing[link[:5]].add(cents)
        for pos in places:
            labels[link[:5], pos].add((org, cents))
            evidence[link, pos].add((npi, org, pos in allowed))
    previous = set()
    relaxed = set()
    compatible = set()
    strict = set()
    retained_roles = Counter()
    reasons = Counter()
    disjoint = Counter()
    for link in prior:
        code, cents, raw = link[4:]
        prior_orgs = set()
        any_conflict = False
        for pos in raw.split(","):
            ids = evidence[link, pos]
            clear = all(exact[code, pos, n, o] == {cents} for n, o, _ in ids)
            clinical = all(valid for _, _, valid in ids)
            if clinical:
                prior_orgs.update(o for _, o, _ in ids)
                any_conflict |= not clear
            if clear and len(labels[link[:5], pos]) == 1:
                relaxed.add(link)
                if not clinical and link not in kept:
                    disjoint[f"{code} {link[3]} POS {pos}"] += 22
                if clinical:
                    compatible.add(link)
                    clean_npi = all(
                        npi_amounts[code, pos, n] == {cents} for n, _, _ in ids
                    )
                    clean_bill = all(
                        bill_amounts[code, pos, o] == {cents} for _, o, _ in ids
                    )
                    if clean_npi and clean_bill:
                        strict.add(link)
                    if link in kept:
                        retained_roles[clean_npi, clean_bill] += 1
        if len(existing[link[:5]]) == 1 and len(prior_orgs) == 1 and not any_conflict:
            previous.add(link)
        else:
            flags = [
                name
                for flag, name in [
                    (any_conflict, "same NPI and biller conflict"),
                    (len(existing[link[:5]]) > 1, "multiple display amounts"),
                    (len(prior_orgs) > 1, "multiple display billers"),
                ]
                if flag
            ]
            reasons[" + ".join(flags)] += 22
    require(previous == kept, "Earlier KY screen not reproduced")
    return settings, relaxed, compatible, strict, retained_roles, reasons, disjoint


def units(links):
    return {(r[0], r[4]) for r in links}


def counts(links, scale=22):
    return {
        "links": len(links) * scale,
        "services": len(units(links)) * scale,
        "listings": len({r[0] for r in links}) * scale,
    }


def run():
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "135MB", "max_temp_directory_size": "0GB"}
    ) as d:
        plans, rows, prior, kept = cohort(d)
    require(
        len(prior) * 22 == 51766 and len(kept) * 22 == 20504 and kept <= prior,
        "Base counts",
    )
    require(hashfile(LOSS) == LOSS_SHA, "Loss drift")
    removed = {r[0] for r in prior} - {r[0] for r in kept}
    with LOSS.open() as f:
        lost = {
            (r["plan"], r["county"])
            for r in csv.DictReader(f)
            if r["plan"].startswith("72001KY") and r["reason"] == "centene"
        }
    require(lost == {(p, c) for p in plans for c in removed}, "Loss reconciliation")
    settings, relaxed, compatible, strict, peer, reasons, disjoint = analyze(
        rows, prior, kept
    )
    require(
        sum(reasons.values()) == 31262
        and counts(relaxed)["links"] == 21098
        and compatible == kept,
        "POS result drift",
    )
    missed = relaxed - compatible - kept
    return {
        "prior": counts(prior),
        "kept": counts(kept),
        "lost_counties": sorted(removed),
        "lost_services": 22 * len(units(prior) - units(kept)),
        "raw_price_settings": dict(settings),
        "earlier_holds": dict(reasons),
        "wrong_role_places": dict(disjoint),
        "broader_review_only_counties": sorted(
            {r[0] for r in kept} - {r[0] for r in strict}
        ),
        "split_before_role": counts(relaxed),
        "role_compatible": counts(compatible),
        "role_recovered": counts(compatible - kept),
        "role_new_services": 22 * len(units(compatible) - units(kept)),
        "retained_exclusions": counts(kept - compatible),
        "broader_peer_agreement": counts(strict),
        "retained_pos_by_peer_agreement": [
            {"npi": n, "bill": b, "links": v * 22} for (n, b), v in sorted(peer.items())
        ],
        "rejected_without_role": {
            k: v * 22 for k, v in Counter(x[4] for x in missed).items()
        },
        "scope": "Historical product evidence only. Peer differences are review signals, not confirmed site conflicts.",
        "verified_gains": 0,
    }


if __name__ == "__main__":
    with reservation(0):
        print(json.dumps(run(), sort_keys=True, indent=2))
