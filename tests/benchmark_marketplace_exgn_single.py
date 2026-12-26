"""Historical single-code route checks. Local only. No provider or plan attribution."""

import gzip
import hashlib
import json
import tempfile
from pathlib import Path

import duckdb
import ijson

from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

OUT = ROOT / "reports/national-coordination/integration"
PARENT = OUT / "exgn-legacy-q6nfhj7i"
PIN = "3863f4ba8c60f8d5e37c9f9d7d08ad31e59c6cba673de9471785022b7c0d922b"
CHECK = {"MS": "12001", "LA": "90785", "NC": "J0606", "OK": "J0606", "TN": "J0606"}
SETTING = (
    ROOT
    / "normalized/national-coverage/settings/4aa7ee4ba8a9a7a4d84d502c4edf4aef61e3fcb8d8b6e248787b81f09f1a4cf5"
)


def parent():
    p = PARENT / "report.json"
    require(hashfile(p) == PIN, "Receipt drift")
    return json.loads(p.read_bytes())["input"]["states"]


class Hashed:
    def __init__(self, f):
        self.stream = f
        self.h = hashlib.sha256()

    def read(self, n=-1):
        data = self.stream.read(n)
        self.h.update(data)
        return data


REMAINDER = dict.fromkeys(("AZ", "OH", "TX"), "J0606")
FRAME = OUT / "exgn-single-review-334lg8bj/evidence.json"
FRAME_SHA = "c9bf62db438340348ad916be6948150867ce3141fe286325cc47d6e21714d500"


def capture(out, *, remainder=False):
    from decimal import Decimal

    chosen = REMAINDER if remainder else CHECK
    sources = parent()
    paths = {
        s: ROOT / "archive/blobs" / r["sha"][:2] / (r["sha"] + ".gz")
        for s, r in sources.items()
        if s in chosen
    }
    total = sum(f.stat().st_size for f in paths.values())
    require(
        total <= (250_000_000 if remainder else 100_000_000)
        and set(paths) == set(chosen),
        "Read limit",
    )
    print("Compressed", total, flush=True)
    receipt = {}
    for s, path in sorted(paths.items()):
        items = []
        with path.open("rb") as f:
            wrapped = Hashed(f)
            with gzip.GzipFile(fileobj=wrapped) as stream:
                for i, row in enumerate(ijson.items(stream, "in_network.item")):
                    if row["billing_code"] != chosen[s]:
                        continue
                    if remainder:
                        for block in row["negotiated_rates"]:
                            for price in block["negotiated_prices"]:
                                require(
                                    type(price["negotiated_rate"]) in (Decimal, int),
                                    "Unexpected price type",
                                )
                    items.append(
                        {
                            "item": i,
                            "context": {
                                k: v
                                for k, v in row.items()
                                if k not in ("name", "description", "negotiated_rates")
                            },
                            "blocks": row["negotiated_rates"],
                        }
                    )
        require(
            wrapped.h.hexdigest() == sources[s]["sha"] and items, "Incomplete replay"
        )
        dest = out / (s + ".json")
        dest.write_text(json.dumps(items, default=str))
        receipt[s] = {
            "sha": sources[s]["sha"],
            "code": chosen[s],
            "hash": hashfile(dest),
            "items": len(items),
            "blocks": sum(len(x["blocks"]) for x in items),
        }
        print(s, len(items), receipt[s]["blocks"], flush=True)
    (out / "receipt.json").write_text(
        json.dumps({"parent": PIN, "compressed": total, "files": receipt}, indent=2)
    )


TERMS = OUT / "exgn-single-terms-0km04uog"
TERMS_SHA = "3f9ddb0913318d9d0b3428599abadb37c4a263343ce3b64abf60373f4ddcd8c1"
ORIGINALS = OUT / "admission-originals-hje8xeis"


REPLAY = OUT / "exgn-remainder-terms-v0hi5d1_"
REPLAY_SHA = "060bbe4be3e61feb5bc5555bf52e89253c737786f13262c15acf380f5188302b"


def review_remainder(out):
    """Resolve source-local group and all NPI or billing peers. Never infer a site."""
    from scripts.marketplace_admission_scopes import classify

    receipt = REPLAY / "receipt.json"
    require(
        hashfile(receipt) == REPLAY_SHA and hashfile(FRAME) == FRAME_SHA, "Pin drift"
    )
    frame = json.loads(FRAME.read_bytes())
    sources = parent()
    files = json.loads(receipt.read_bytes())["files"]
    rows = [r for r in frame["rows"] if r["state"] in REMAINDER]
    require(
        len(rows) == len(REMAINDER)
        and {r["state"] for r in rows} == set(REMAINDER)
        and sum(r["listings"] for r in rows) == 47,
        "Target drift",
    )
    for row in rows:
        s = row["state"]
        (m,) = row["members"]
        target = m["provider_group_id"]
        g = ORIGINALS / (s + ".json.gz")
        t = REPLAY / (s + ".json")
        require(
            hashfile(g) == frame["sources"][s]["groups"]
            and hashfile(t) == files[s]["hash"]
            and files[s]["sha"] == frame["sources"][s]["sha"] == sources[s]["sha"]
            and row["code"] == files[s]["code"] == REMAINDER[s],
            "Source drift",
        )
        groups = json.loads(gzip.decompress(g.read_bytes()))["groups"]

        def members(gid, groups=groups):
            for part in groups[str(gid)][1]["provider_groups"]:
                tin = part["tin"]
                yield (
                    set(map(str, part["npi"])),
                    (tin["type"], str(tin["value"]).replace("-", "")),
                )

        npi = str(m["npi"])
        billers = {bill for people, bill in members(target) if npi in people}
        require(
            len(billers) == 1 and next(iter(billers))[0] == "ein", "Billing mismatch"
        )
        peers = {}
        for gid in map(int, groups):
            people = list(members(gid))
            same_person = any(npi in ns for ns, _ in people)
            same_biller = any(tin in billers for _, tin in people)
            if same_person or same_biller:
                peers[gid] = {
                    "same_npi": same_person,
                    "same_biller": same_biller,
                    "same_pair": any(
                        npi in ns and tin in billers for ns, tin in people
                    ),
                    "original_index": groups[str(gid)][0],
                    "terms": [],
                }
        for item in json.loads(t.read_bytes()):
            ctx = item["context"]
            require(
                ctx["billing_code_type"] == "HCPCS"
                and ctx["billing_code"] == row["code"],
                "Wrong code",
            )
            for j, block in enumerate(item["blocks"]):
                require(
                    set(block) == {"provider_references", "negotiated_prices"}
                    and all(str(i) in groups for i in block["provider_references"]),
                    "Unresolved group",
                )
                for gid in block["provider_references"]:
                    if gid not in peers:
                        continue
                    for k, price in enumerate(block["negotiated_prices"]):
                        cents, kind = classify(ctx, price)
                        peers[gid]["terms"].append(
                            {
                                "locator": [item["item"], j, k],
                                "context": ctx,
                                "price": price,
                                "cents": cents,
                                "kind": kind,
                            }
                        )
        require(
            any(x["cents"] in row["cents"] for x in peers[target]["terms"]),
            "Anchor mismatch",
        )
        row["source"] = files[s]["sha"]
        row["peers"] = peers
        print(
            s,
            row["listings"],
            len(peers),
            [
                (g, x["cents"], x["kind"], x["price"].get("additional_information"))
                for g, p in peers.items()
                for x in p["terms"]
            ],
        )
    dest = out / "review.json"
    dest.write_text(
        json.dumps(
            {
                "frame": FRAME_SHA,
                "capture": REPLAY_SHA,
                "script": hashfile(Path(__file__)),
                "verified_gains": 0,
                "private": True,
                "rows": rows,
                "limits": "Historical only. Peers include all groups in the same file sharing NPI or billing identity. Locators zero based. No revenue-condition interpretation, office use, hospital attribution or current participation.",
            },
            indent=2,
        )
    )
    print(dest, hashfile(dest))


def inspect(d, out):
    from collections import Counter, defaultdict

    from scripts.broad_roster import ROLES
    from scripts.marketplace_admission_scopes import classify
    from scripts.marketplace_uhc_sites import MATCH, MATCHSHA, REGISTRY
    from scripts.national_prices import BASE
    from scripts.national_release import web

    q = d.execute
    src = parent()
    meta = json.loads((PARENT / "report.json").read_bytes())
    f = TERMS / "receipt.json"
    require(hashfile(f) == TERMS_SHA and hashfile(MATCH) == MATCHSHA, "Receipt drift")
    files = json.loads(f.read_bytes())["files"]
    listing = PARENT / "listings.parquet"
    require(hashfile(listing) == meta["outputs"][listing.name], "Listing drift")
    d.read_parquet(str(listing)).create_view("listings")
    d.read_parquet(str(MATCH)).create_view("hospitals")
    evidence = []
    pins = {}
    for (s,) in q(
        "select distinct state from listings where codes=1 order by 1"
    ).fetchall():
        code = CHECK.get(s, "J0606")
        h = src[s]["sha"]
        root = SETTING / h
        pf = Path(src[s]["release"])
        receipt = json.loads((root / "audit.json").read_bytes())
        require(
            receipt["digest"] == h
            and receipt["meta"]["last_updated_on"] == "2026-12-01",
            "Route mismatch",
        )
        pins[s] = {"setting": hashfile(root / "audit.json"), "sha": h}
        for table in ["rates", "providers", "rate_providers"]:
            d.read_parquet(str(root / (table + ".parquet"))).create_view(
                table, replace=True
            )
        g = ORIGINALS / (s + ".json.gz")
        r = json.loads((ORIGINALS / (s + ".receipt.json")).read_bytes())
        require(hashfile(g) == r["file"] and r["sha"] == h, "Group mismatch")
        pins[s]["groups"] = r["file"]
        groups = json.loads(gzip.decompress(g.read_bytes()))["groups"]
        raw = defaultdict(list)
        if s in files:
            t = TERMS / (s + ".json")
            require(
                files[s]["sha"] == h and hashfile(t) == files[s]["hash"], "Term drift"
            )
            for item in json.loads(t.read_bytes()):
                for j, b in enumerate(item["blocks"]):
                    for k, price in enumerate(b["negotiated_prices"]):
                        for gid in b["provider_references"]:
                            cents, kind = classify(item["context"], price)
                            raw[gid].append(
                                [
                                    item["item"],
                                    j,
                                    k,
                                    cents,
                                    kind,
                                    price.get("additional_information"),
                                ]
                            )
        codepath = PARENT / (s + ".parquet")
        require(hashfile(codepath) == meta["outputs"][s + ".parquet"], "Codes drift")
        rows = q(
            """with targets as (select county,network,count(*) plans from listings where state=? and codes=1 group by all)
            select t.county,t.plans,p.provider_id,v.provider,v.city,p.code,p.role,p.cents,p.snapshot
            from targets t join read_parquet(?) p using(county,network) join read_parquet(?) v using(county,provider_id)
            where p.code=? and p.sources=[?] and p.basis='negotiated' and p.modifier='' order by all""",
            [s, str(pf), str(pf.with_name("providers.parquet")), code, h],
        ).fetchall()
        if s == "MS":
            roster = BASE / s / (h + ".parquet")
            providerrows = q(
                "select distinct county,org,practice,city from read_parquet(?) where code=?",
                [str(roster), code],
            ).fetchall()
        else:
            roster = (
                ROOT / "compact/broad-20261223/prices" / h / "providers.jsonl"
                if s != "TX"
                else next(
                    (ROOT / "compact/national-coverage").glob(
                        "*/prices/" + h + "/providers.jsonl"
                    )
                )
            )
            providerrows = [
                (x["county"], x["org"], x["practice"], x["city"])
                for x in map(json.loads, roster.open())
            ]
        pins[s]["roster"] = hashfile(roster)
        q(
            """create or replace temp table locals as
            with linked as (select distinct provider_group_id,rate_group_id,negotiated_rate,negotiated_type,setting,billing_class,
            service_codes,modifiers,expiration_date,negotiation_arrangement from rates join rate_providers using(rate_group_id) where billing_code=?)
            select l.*,p.npi,p.business_name,'t'||replace(p.tin,'-','') org,r.kind,r.tax,r.county,r.organization,r.city,
            exists(select 1 from hospitals m where m.state=r.state and m.county=r.county and m.npi=r.npi) hospital
            from linked l join providers p using(provider_group_id) join read_parquet(?) r using(npi)
            where r.state=? and r.county in (select county from listings where codes=1 and state=?)""",
            [code, str(REGISTRY), s, s],
        )
        for county, n, pid, name, city, c, role, amounts, snap in rows:
            orgs = {
                org
                for co, org, label, loc in providerrows
                if co == county
                and web.tidy_name(label) == name
                and loc.upper() == city.upper()
            }
            # The release can reuse an earlier display label for the same org.
            # Keep these as leads only, even with one city and source candidate.
            candidate_orgs = orgs or {
                org
                for co, org, _, loc in providerrows
                if co == county and loc.upper() == city.upper()
            }
            record = {
                "candidate_orgs": len(candidate_orgs),
                "state": s,
                "county": county,
                "listings": n,
                "provider_id": pid,
                "code": c,
                "role": role,
                "org_count": len(orgs),
                "cents": amounts,
                "snapshot": snap,
                "members": [],
            }
            evidence.append(record)
            cur = q(
                "select * from locals where county=? order by provider_group_id,rate_group_id,npi",
                [county],
            )
            for v in cur.fetchall():
                x = dict(zip([y[0] for y in cur.description], v, strict=True))
                if x["org"] not in candidate_orgs:
                    continue
                gid = x["provider_group_id"]
                group = groups[str(gid)][1]["provider_groups"]
                direct = [
                    m
                    for m in group
                    if x["npi"] in map(str, m["npi"])
                    and "t" + str(m["tin"]["value"]).replace("-", "") == x["org"]
                ]
                require(direct, "NPI or TIN drift")
                member = {
                    k: v
                    for k, v in x.items()
                    if k not in {"org", "business_name", "organization", "city"}
                }
                member.update(
                    same_city=city.upper() == x["city"].upper(),
                    role_compatible=any(
                        t.startswith(ROLES[role]) for t in x["tax"].split()
                    ),
                    registry_name_match=bool(x["organization"])
                    and web.tidy_name(x["organization"]) == name,
                    registry_raw_match=bool(x["organization"])
                    and all(
                        web.tidy_name(z["tin"]["business_name"])
                        == web.tidy_name(x["organization"])
                        for z in direct
                    ),
                    group_size=sum(len(z["npi"]) for z in group),
                    raw_ein=all(z["tin"]["type"] == "ein" for z in direct),
                    raw_business_match=all(
                        web.tidy_name(z["tin"]["business_name"]) == name for z in direct
                    ),
                    raw_terms=raw.get(gid),
                )
                record["members"].append(member)
            members = record["members"]
            print(
                s,
                county,
                len(orgs),
                len(members),
                Counter(
                    (
                        x["kind"],
                        x["hospital"],
                        x["registry_name_match"],
                        x["same_city"],
                        x["role_compatible"],
                    )
                    for x in members
                ),
                sorted(
                    {(p[3], p[4]) for x in members for p in x["raw_terms"] or []},
                    key=str,
                ),
                flush=True,
            )
    require(
        len(evidence) == 23
        and sum({x["county"]: x["listings"] for x in evidence}.values()) == 336,
        "Frame drift",
    )
    (out / "evidence.json").write_text(
        json.dumps(
            {
                "private": True,
                "parent": PIN,
                "sources": pins,
                "terms": TERMS_SHA,
                "script": hashfile(Path(__file__)),
                "verified_gains": 0,
                "rows": evidence,
                "limits": "Single-code held listings only. Source provider references by local county registry and compact name/city match. When org_count is zero a same-city lead cannot be treated as equivalent. No treatment, billing or participation conclusion. Missing raw_terms means conditions untested.",
            },
            default=str,
            indent=2,
        )
    )


if __name__ == "__main__":
    import sys

    with reservation(50000000):
        if sys.argv[1:] == ["--review-remainder"]:
            review_remainder(
                Path(
                    tempfile.mkdtemp(
                        prefix="exgn-remainder-review-", dir=data_directory(OUT)
                    )
                )
            )
        elif sys.argv[1:] == ["--capture-remainder"]:
            out = Path(
                tempfile.mkdtemp(
                    prefix="exgn-remainder-terms-", dir=data_directory(OUT)
                )
            )
            print(out, flush=True)
            capture(out, remainder=True)
            print(hashfile(out / "receipt.json"))
        elif sys.argv[1:] == ["--capture"]:
            capture(
                Path(
                    tempfile.mkdtemp(
                        prefix="exgn-single-terms-", dir=data_directory(OUT)
                    )
                )
            )
        else:
            out = Path(
                tempfile.mkdtemp(prefix="exgn-single-review-", dir=data_directory(OUT))
            )
            print(out, flush=True)
            with duckdb.connect(
                config={
                    "threads": 1,
                    "memory_limit": "300MB",
                    "max_temp_directory_size": "0B",
                    "temp_directory": "",
                }
            ) as db:
                inspect(db, out)
