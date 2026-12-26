"""Private Centene split-ZIP review. Never promote street ranges to service-site or active-plan proof."""

import gzip
import json
import re
import struct
import tempfile
import zipfile
from decimal import Decimal
from pathlib import Path

import duckdb

from scripts.broad_roster import ROLES, wa
from scripts.marketplace_basket import basket
from scripts.national_address import street_keys
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

SOURCE = ROOT / "reports/national-coordination/discovery/ga-ky-ranges-v1-r30wl_oc"
DAC = Path(
    "/home/timothycrosley/.codex/worktrees/national-discovery/benefitpredict/build/discovery-census/ga-ky.json.gz"
)
DIRECTORY = ROOT / "reports/national-discovery/ambetter-directory-dcj47l_y"
REG = ROOT / "staging/national-providers-20261220/registry.parquet"
TIGER = ROOT / "raw/national-discovery/tiger25"
PIN = "1971e01463322f7f50173828e39f4fbfee7c1bbc768f2e96f317b772a845ebd7"
SPECS = {
    "mental": {"MENTAL HEALTH COUNSELOR", "CLINICAL SOCIAL WORKER"},
    "primary": {"INTERNAL MEDICINE"},
    "skin": {"DERMATOLOGY"},
}
CODES = {"90791", "90832", "90839", "11402", "99397"}


def load(path, digest):
    require(hashfile(path) == digest, f"Drift {path.name}")
    return json.loads(
        gzip.decompress(path.read_bytes())
        if path.suffix == ".gz"
        else path.read_bytes()
    )


def dbf(path, pin):
    require(hashfile(path) == pin, "TIGER hash")
    with zipfile.ZipFile(path) as z, z.open(path.stem + ".dbf") as f:
        count, start, size = struct.unpack_from("<IHH", f.read(32), 4)
        require(count * size < 90_000_000 and start % 32 == 1, "DBF bounds")
        fields = {}
        pos = 1
        for _ in range((start - 33) // 32):
            h = f.read(32)
            fields[h[:11].rstrip(b"\0").decode()] = slice(pos, pos + h[16])
            pos += h[16]
        require(pos == size and f.read(1) == b"\r", "DBF header")
        for i in range(1, count + 1):
            row = f.read(size)
            require(len(row) == size and row[0] == 32, "DBF row")
            yield i, {k: row[v].strip().decode("latin1") for k, v in fields.items()}


def contains(row, s, num):
    start, end = row[s + "FROMHN"], row[s + "TOHN"]
    require(start.isdecimal() and end.isdecimal(), "Uncertain range")
    lo, hi = sorted((int(start), int(end)))
    if not lo <= num <= hi:
        return False
    require(
        lo % 2 == hi % 2
        and row["PARITY" + s] == "EO"[lo % 2]
        and row["OFFSET" + s] == "N",
        "Parity or offset",
    )
    return num % 2 == lo % 2


def verify_range(geo, files):
    number, name = geo["street"].split(" ", 1)

    def rows(county, kind):
        p = TIGER / f"tl_2025_{county}_{kind}.zip"
        return dbf(p, files[p.name]["sha256"])

    matches = []
    for county in geo["candidates"]:
        for i, row in rows(county, "addrfeat"):
            for side in "LR":
                if (
                    row["ZIP" + side] != geo["postal"]
                    or street_keys("1 " + row["FULLNAME"])[-1]
                    != street_keys("1 " + name)[-1]
                ):
                    continue
                if contains(row, side, int(number)):
                    matches.append(
                        [
                            county,
                            i,
                            side,
                            row["TFID" + side],
                            row["TLID"],
                            row["FULLNAME"],
                            row[side + "FROMHN"],
                            row[side + "TOHN"],
                            row["PARITY" + side],
                        ]
                    )
    require(
        len(matches) == 1 and matches == geo["hits"] and not geo["uncertain"],
        "Range ambiguity",
    )
    c = geo["county"]
    faces = [
        [i, row["ZCTA5CE20"]]
        for i, row in rows(c, "faces")
        if row["TFID"] == matches[0][3]
        and row["LWFLAG"] == "L"
        and row["STATEFP"] + row["COUNTYFP"]
        == row["STATEFP20"] + row["COUNTYFP20"]
        == c
    ]
    require(
        matches[0][0] == c and faces == [geo["face"]] and faces[0][1] == geo["postal"],
        "Land face",
    )


def norm(text):
    return re.sub("[^A-Z0-9]", "", text.upper())


def valid(term, role):
    amount = Decimal(str(term["negotiated_rate"]))
    code = term["billing_code"]
    return (
        term["billing_code_type"] == "CPT"
        and code in CODES
        and term["multiplicity"] == 1
        and term["tin_type"] == "ein"
        and term["negotiation_arrangement"] == "ffs"
        and term["negotiated_type"] == "negotiated"
        and term["billing_class"] == "professional"
        and term["service_codes"] == "11"
        and term["setting"] == "outpatient"
        and term["modifiers"] == ""
        and term["expiration_date"] == "12/31/9999"
        and amount.is_finite()
        and amount > 0
        and amount * 100 == int(amount * 100)
        and (role, "", ("11",)) in wa.rules("CPT", code)
    )


def prepare(db, meta, digest):
    base = Path(meta["source"])
    ev = load(base / "evidence.json", digest)
    require(
        ev["inputs"]["digest"] == base.name == meta["sha256"]
        and all(hashfile(base / k) == v for k, v in ev["hashes"].items()),
        "Typed evidence",
    )
    require(
        json.loads((base / "meta.json").read_text())["last_updated_on"] == "2026-12-02",
        "Snapshot",
    )
    for name in ["rates", "providers", "rate_providers"]:
        db.read_parquet(str(base / (name + ".parquet"))).create_view(name, replace=True)
    if meta["state"] == "GA":
        return json.loads((base / "groups.json").read_text())
    require(ev["inputs"]["network"] == "Exchange KY", "KY network")
    return {}


def verify_term(db, r, labels, panel):
    t = r["term"]
    require(valid(t, r["role"]), "Office constraints")
    gid = t["provider_group_id"]
    if labels:
        require(labels[str(gid)] == t["labels"], "Source group labels")
    require(panel["label"] in t["labels"], "Network")
    q = db.execute
    group = q(
        """select distinct replace(tin,'-',''),tin_type,business_name from providers
        where provider_group_id=? and npi=?""",
        [gid, r["site"]["npi"]],
    ).fetchall()
    require(
        len(group) == 1
        and re.fullmatch("[0-9]{9}", group[0][0])
        and group[0][1:] == ("ein", t["business_name"]),
        "EIN",
    )
    bill = group[0][0]
    query = q(
        """select rates.* from rates semi join rate_providers using(rate_group_id)
       where rate_group_id=?""",
        [t["rate_group_id"]],
    )
    keys = [k[0] for k in query.description]
    require(query.fetchall() == [tuple(t[k] for k in keys)], "Term discrepancy")
    peers = q(
        """select distinct provider_group_id,rate_group_id,replace(tin,'-',''),tin_type,business_name
        from rates join rate_providers using(rate_group_id) join providers using(provider_group_id)
        where (replace(tin,'-','')=? or npi=?) and billing_code=? and coalesce(modifiers,'')=''
        and billing_class='professional' and (coalesce(service_codes,'')='' or list_contains(string_split(service_codes,','),'11'))""",
        [bill, r["site"]["npi"], t["billing_code"]],
    ).fetchall()
    compatible = [
        v for v in peers if not labels or panel["label"] in labels.get(str(v[0]), ())
    ]
    require(
        compatible == [(gid, t["rate_group_id"], *group[0])], "Competing billing terms"
    )
    return bill


RAW = SOURCE.parent / "ga-ky-terms-v1-5lgmus1k"
RAW_HASH = {
    "GA": "1a2b9809ee691a3103910a403dc3c921ca175443afa498056a9737a61bbd5f87",
    "KY": "2589e390aa71bb47ddad7186405adde8c2be59b359e4801648df21d5748b696d",
}


def verify_raw(source, panel, key, t):
    require(
        source["sha256"] == panel["sha256"]
        and source["url"] == panel["url"]
        and source["header"]["last_updated_on"] == "2026-12-02",
        "Source proof",
    )
    row = source["proof"][str(key)]
    require(
        row["single_bill"]
        and row["group"] == t["provider_group_id"]
        and sorted(row["labels"]) == sorted(t["labels"]),
        "Billing scope",
    )
    (raw,) = row["raw"]
    (price,) = raw["prices"]
    require(
        raw["arrangement"] == "ffs"
        and raw["conditions"] == [False]
        and raw["rate_fields"] == ["negotiated_prices", "provider_references"]
        and raw["price_fields"] == [sorted(price)]
        and set(price)
        == {
            "billing_class",
            "expiration_date",
            "negotiated_rate",
            "negotiated_type",
            "service_code",
            "setting",
        }
        and all(
            price[k] == t[k]
            for k in ["billing_class", "expiration_date", "negotiated_type", "setting"]
        )
        and price["service_code"] == ["11"]
        and Decimal(price["negotiated_rate"]) == Decimal(str(t["negotiated_rate"])),
        "Conditions or conflicting rates",
    )
    return row


def review():
    checks = load(SOURCE / "checksums.json", PIN)
    a, d, t, s, g = [
        load(SOURCE / k, checks[k])
        for k in (
            "addresses.json.gz",
            "dac.json.gz",
            "terms.json.gz",
            "scope.json",
            "ranges.json",
        )
    ]
    records = load(DAC, d["dac"])["rows"]["centene"]
    directory = load(DIRECTORY / "evidence.json", a["directory"])
    require(
        (directory["type"], directory["year"], directory["tier"])
        == ("INDIVIDUAL", 2027, "PREFERRED")
        and all(hashfile(DIRECTORY / k) == v for k, v in directory["files"].items()),
        "Directory",
    )
    links = [x for x in g["links"] if x["service_review"] != "hold"]
    require(len(links) == 9 and CODES <= {v[0] for v in basket()}, "Cohort")
    require(hashfile(REG) == a["registry"], "Registry drift")
    for j in sorted({x["geo"] for x in links}):
        verify_range(g["geo"][j], g["files"])
    db = duckdb.connect(
        config={"threads": 1, "memory_limit": "125MB", "max_temp_directory_size": "0GB"}
    )
    q = db.execute
    ids = {d["primary"][x["primary_index"]]["site"]["npi"] for x in links}
    reg = q(
        "select npi,state,postal,city,tax from read_parquet(?) where npi in (from unnest(?)) and kind='1' and county is null",
        [str(REG), sorted(ids)],
    ).fetchall()
    sites = q(
        "select npi,state,postal,city,street,suite,as_of::varchar,accepting,plan_set,shard from read_parquet(?) where npi in (from unnest(?))",
        [str(DIRECTORY / "addresses.parquet"), sorted(ids)],
    ).fetchall()
    out = []
    bills = {}
    current = None
    for x in links:
        r = d["primary"][x["primary_index"]]
        site, y, role, term = r["site"], r["dac"], r["role"], r["term"]
        panel = a["panels"][x["panel"]]
        geo = g["geo"][x["geo"]]
        require(
            site == a["sites"][r["site_index"]]
            and r["panel"] == x["panel"]
            and t["links"][x["panel"]][r["term_index"]]
            == {"site_index": r["site_index"], "role": role, "term": term},
            "Projection",
        )
        require(
            x["county"] == geo["county"]
            and geo["postal"] == site["postal"]
            and site["street"] == geo["street"],
            "Location",
        )
        shared = tuple(site[k] for k in ("npi", "state", "postal", "city"))
        require(
            (*shared, " ".join(site["taxonomy"])) in reg
            and any(v.startswith(ROLES[role]) for v in site["taxonomy"]),
            "Registry specialty",
        )
        require(
            (
                *shared,
                site["street"],
                site["suite"],
                site["as_of"],
                "accepting",
                site["plan_set"],
                site["shard"],
            )
            in sites,
            "Directory address",
        )
        require(
            y in records
            and tuple(y[k] for k in ("npi", "state", "postal", "city")) == shared
            and y["street"] == site["street"].upper()
            and not any((y["suite"], y["suppressed_suite"], site["suite"]))
            and y["specialty"] in SPECS[role]
            and norm(y["business"]) == norm(term["business_name"]),
            "DAC",
        )
        if current != site["state"]:
            current = site["state"]
            source = load(RAW / f"{current}-raw.json", RAW_HASH[current])
            labels = prepare(db, panel, t["typed"][current])
        bill = verify_term(db, r, labels, panel)
        proof = verify_raw(source, panel, x["primary_index"], term)
        token = bills.setdefault(bill, len(bills) + 1)
        cat = Path(panel["catalog"])
        require(
            hashfile(cat)
            == load(cat.parent / "evidence.json", panel["proof"])["files"][cat.name],
            "Catalog",
        )
        plans = {
            v[0]
            for v in q(
                """select distinct plan_id from read_parquet(?) m join read_parquet(?) c using(plan_id)
          where plan_set=? and county=? and network=?""",
                [
                    str(DIRECTORY / "memberships.parquet"),
                    str(cat),
                    site["plan_set"],
                    x["county"],
                    panel["network"],
                ],
            ).fetchall()
        }
        require(plans == set(x["same_id"] + x["new_id_hold"]), "Preferred plan scope")
        for pid in x["same_id"]:
            z = s["plans"][pid]
            require(
                pid not in s["hold"]
                and z["existing"]
                and z["panel"] == x["panel"]
                and z["exchange"] == "Both"
                and z["network_key"] == panel["network"]
                and z["county_status"][x["county"]] == "same plan network area and ZIPs"
                and z["prior"]["PLAN ID"] == z["variant"] == pid + "-01",
                "Plan hold",
            )
        out.append(
            {
                **x,
                "site": site,
                "face": geo,
                "role": role,
                "organization": token,
                "pac": y["pac"],
                "specialty": y["specialty"],
                "snapshot": t["snapshot"],
                "sha": panel["sha256"],
                "term": term,
                "basket": True,
                "raw": proof,
                "age_scope": "65+ only"
                if term["billing_code"] == "99397"
                else "unverified",
                "tier": "PREFERRED",
                "dac": y,
            }
        )
    db.close()
    pairs = {(pid, x["county"]) for x in out for pid in x["same_id"]}
    units = {
        (pid, x["county"], x["term"]["billing_code"])
        for x in out
        for pid in x["same_id"]
    }
    return {
        "input": PIN,
        "dac": d["dac"],
        "rows": out,
        "pairs": len(pairs),
        "units": len(units),
        "organizations": len(bills),
        "credit": 0,
        "hold": "Product evidence only. Street-range inference, not proof of service at an office. No 2027 active price, age or patient applicability claim. Preserve new ID, procedure and age holds.",
    }


REPORT = ROOT / "reports/national-discovery/ambetter-ranges-27diaand"
REPORT_SHA = "8d2eee914b329b5c8943d328781541905f06619a67a292388821ee7116a9e301"


def apply(db, folder=REPORT):
    """After current_basket generation, record review rows without coverage credit."""
    report = load(Path(folder) / "review.json", REPORT_SHA)
    codes = {v[0] for v in basket()}
    require(report["input"] == PIN and report["credit"] == 0, "Not a held review")
    values = []
    for row in report["rows"]:
        term = row["term"]
        code = term["billing_code"]
        state = row["site"]["state"]
        county = row["county"]
        for plan in row["same_id"] + row["new_id_hold"]:
            lookup = db.execute(
                "select current_services,denominator from current_basket where state=? and plan=? and county=?",
                (state, plan, county),
            ).fetchall()
            require(
                len(lookup) <= 1 and (not lookup or lookup[0][1] == len(codes)),
                "Unknown basket",
            )
            prior = lookup[0][0] if lookup else None
            values.append(
                (
                    state,
                    county,
                    plan,
                    row["panel"],
                    row["primary_index"],
                    row["site"]["npi"],
                    row["pac"],
                    row["organization"],
                    code,
                    row["role"],
                    term["setting"],
                    term["service_codes"],
                    term["billing_class"],
                    term["negotiated_type"],
                    row["age_scope"],
                    row["service_review"],
                    plan in row["new_id_hold"],
                    code in codes,
                    prior,
                    row["snapshot"],
                    term["expiration_date"],
                    row["sha"],
                    term["provider_group_id"],
                    term["rate_group_id"],
                    report["hold"],
                    REPORT_SHA,
                    0,
                )
            )
    db.execute("""create table if not exists held_site_review(
       state,county,plan,panel,primary_index,npi,pac,organization,code,role,setting,pos,billing_class,basis,
       age_scope,service_review,new_id_hold,basket,current_services,snapshot,expires,sha,provider_group_id,
       rate_group_id,limitations,proof,credit check(credit=0),primary key(proof,primary_index,plan,county)) without rowid""")
    db.execute("delete from held_site_review where proof=?", (REPORT_SHA,))
    db.executemany(
        "insert into held_site_review values (" + ",".join("?" * 27) + ")", values
    )
    summary = {}
    for new, key in [(0, "same_id"), (1, "new_id_hold")]:
        pairs, empty, priced, missing = db.execute(
            """select count(*),coalesce(sum(n=0),0),coalesce(sum(n>0),0),coalesce(sum(n is null),0)
             from (select plan,county,max(current_services) n from held_site_review where proof=? and new_id_hold=? and basket group by plan,county)""",
            (REPORT_SHA, new),
        ).fetchone()
        units = db.execute(
            """select count(*) from (select distinct plan,county,code from held_site_review where proof=? and new_id_hold=? and basket)""",
            (REPORT_SHA, new),
        ).fetchone()[0]
        summary[key] = {
            "pairs": pairs,
            "empty": empty,
            "already_priced": priced,
            "missing_listing": missing,
            "basket_units": units,
        }
    return {"held": summary, "credit": 0, "report": REPORT_SHA}


if __name__ == "__main__":
    report = review()
    with reservation(1000000) as root:
        folder = Path(
            tempfile.mkdtemp(
                prefix="ambetter-ranges-",
                dir=data_directory(root / "reports/national-discovery"),
            )
        )
        p = folder / "review.json"
        p.write_text(json.dumps(report, indent=2))
        print(p, hashfile(p), report["pairs"], report["units"], report["organizations"])
