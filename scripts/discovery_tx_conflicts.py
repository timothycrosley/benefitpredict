"""Audit all competing TX professional schedules before singleton filtration."""

import hashlib
import json
from collections import Counter
from compression import zstd
from pathlib import Path

import duckdb

from scripts.discovery_tx_ranges import BASE, FOLDER, LEADS, digest, require
from scripts.wa_storage import ROOT

RANGES = "9f295a01057f72bf103d2fe2763988d3b378b0c9ae147724bb38551c13296d7d"


def run(db):
    r = BASE.parent
    path = r / "ambetter-tx-t3g7yw9_/evidence.json"
    require(
        digest(path)
        == "d9175296761c24b6dffd4eb215407b0344832ddb7af4cfd8174131b64c60628c"
        and digest(BASE / "leads.parquet") == LEADS,
        "Changed target",
    )
    p = Path(json.loads(path.read_bytes())["source"])
    require(
        digest(p / "evidence.json")
        == "5c6f90d3ff28f4252236b21a901947cca19dfddd5c359f8931546e557d44a033",
        "Changed proof",
    )
    proof = json.loads((p / "evidence.json").read_bytes())
    require(
        all(digest(p / name) == sha for name, sha in proof["hashes"].items()), "Drift"
    )
    sha = p.name
    with zstd.open(ROOT / "archive/blobs/cd" / (sha + ".json.zst"), "rb") as f:
        head = f.read(1024)
    pin = hashlib.sha256(head).hexdigest()
    require(
        pin == "50d4f09f67299127d53c6b839a612998c3cef30c6759e5150983f235f9e5b83e"
        and b'"last_updated_on": "2026-12-07"' in head,
        "Snapshot",
    )

    def q(sql):
        return db.execute(sql).fetchall()

    d = r / "tx29418-target-adcckvdy"
    m = json.loads(path.read_bytes())
    p = Path(m["source"])
    g = {int(k): v for k, v in json.loads((p / "groups.json").read_bytes()).items()}
    for sql in [
        f"create temp table l as select distinct npi,code,provider_group_id,rate_group_id,negotiated_rate from '{d}/leads.parquet'",
        f"create temp table h as select provider_group_id,replace(tin,'-','') bill,npi,business_name from '{p}/providers.parquet' where npi in (select npi from l)",
        "create temp table t as select distinct l.*,bill from l join h using(provider_group_id,npi)",
        f"create temp table allb as select distinct provider_group_id,replace(tin,'-','') bill from '{p}/providers.parquet' where replace(tin,'-','') in (select bill from t)",
        f"""create temp table rr as select a.*,b.* exclude (rate_group_id) from '{p}/rate_providers.parquet' a join '{p}/rates.parquet' b using(rate_group_id) where billing_code_type='CPT' and billing_class='professional' and coalesce(modifiers,'')='' and (coalesce(service_codes,'')='' or list_contains(string_split(service_codes,','),'11'))""",
        "create temp table conflict as select distinct t.*,rr.provider_group_id other,rr.rate_group_id alt,rr.negotiated_rate amount,rr.negotiated_type,rr.service_codes,rr.setting,rr.negotiation_arrangement from t join allb b using(bill) join rr on rr.provider_group_id=b.provider_group_id and rr.billing_code=t.code where rr.provider_group_id!=t.provider_group_id or rr.rate_group_id!=t.rate_group_id or rr.negotiated_rate!=t.negotiated_rate",
    ]:
        q(sql)
    require(
        q("select count(*) from t")[0][0]
        == q("select count(distinct (npi,code)) from l")[0][0]
        == 2290,
        "Target duplicates",
    )
    require(
        q(f"select distinct expiration_date from '{p}/rates.parquet'")
        == [("12/31/9999",)],
        "Date overlap",
    )
    db.execute(
        "create temp table panel as select unnest(?) as other",
        [sorted(k for k, v in g.items() if "Exchange TX" in v)],
    )
    q(
        """create temp table flags as select c.*,p.other is not null tx,h.npi is not null same_npi from conflict c left join panel p using(other) left join h on h.npi=c.npi and h.bill=c.bill and h.provider_group_id=c.other"""
    )
    db.execute(
        "create temp table mask as select npi,code,bool_or(tx) overlap,bool_or(tx and amount!=negotiated_rate) differing,bool_or(tx and same_npi) direct_overlap,bool_or(tx and same_npi and amount!=negotiated_rate) direct_diff from flags group by npi,code"
    )
    flags = {
        (n, c): dict(
            zip(["overlap", "differing", "direct_overlap", "direct_diff"], [x, y, u, v])
        )
        for n, c, x, y, u, v in q("select * from mask")
    }
    stats = Counter(k for vs in flags.values() for k, v in vs.items() if v)
    geo = FOLDER / "tx-ranges.json"
    require(digest(geo) == RANGES, "Geography")
    checks = []
    for i, x in enumerate(json.loads(geo.read_bytes())["rows"]):
        a = x["lead"]
        k = a["npi"], a["code"]
        checks.append(
            {
                "index": i,
                "county": a["target"],
                "code": k[1],
                "conflict": flags.get(k, {}),
                "additional_review": not flags.get(k, {}).get("overlap", False),
            }
        )
    groups = q(
        "select other,alt,count(distinct npi) from flags where code='99213' and tx and same_npi group by 1,2 order by 1"
    )
    require(all(n == 10 for _, _, n in groups) and len(groups) == 4, "Priority drift")
    schedules = []
    for group, rg, n in [(3639, 29279, 10)] + groups:
        cur = db.execute(
            "select * from read_parquet(?) where rate_group_id=? order by service_codes,modifiers",
            [str(p / "rates.parquet"), rg],
        )
        schedules.append(
            {
                "group": group,
                "rate_group": rg,
                "labels": g[group],
                "npis": n,
                "rows": [
                    dict(zip([c[0] for c in cur.description], row))
                    for row in cur.fetchall()
                ],
            }
        )
    return {
        "checked": "2026-12-25",
        "header_prefix_1024": pin,
        "source": m["url"],
        "raw_logical_digest_from_reader": sha,
        "snapshot": proof["inputs"]["date"],
        "files": proof["hashes"],
        "targets": LEADS,
        "target_npi_codes": 2290,
        "same_bill_exchange_tx": stats,
        "priority_99213": schedules,
        "geo": RANGES,
        "geographic_checks": checks,
        "limits": "Same biller schedules across listed provider groups. Direct overlap means same NPI inside biller, never a direct price. Additional review indicates no competing same-bill amount or group in this typed screen only. Source prefix checked, full raw conditions not checked. No assignment from filename or sentinel.",
    }


if __name__ == "__main__":
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "210MB", "temp_directory": ""}
    ) as db:
        report = run(db)
    p = FOLDER / "tx-conflicts.json"
    with p.open("x") as f:
        json.dump(report, f, sort_keys=True, indent=2)
    print(
        digest(p),
        report["same_bill_exchange_tx"],
        Counter(
            (x["county"], x["code"])
            for x in report["geographic_checks"]
            if x["additional_review"]
        ),
    )
