"""Historical practice-level observations for offline review, never a patient quote."""

import json
import re
from pathlib import Path

import duckdb

from .alternatives import _check


def _tables(db, folder, panel, meta):
    if not re.fullmatch("[A-Z]{2}(?:-[A-Za-z0-9_-]+)?", panel):
        raise ValueError("Invalid panel")
    for t in ["result", "terms"]:
        p = Path(folder) / (panel + "-" + t + ".parquet")
        _check(p, meta["files"][t])
        db.read_parquet(str(p)).create_view(t, replace=True)


def historical_practices(
    folder: Path,
    *,
    report_sha256: str,
    plan_id: str,
    county: str,
    code: str,
    modifiers: tuple[str, ...] = (),
) -> list[dict]:
    """Look up professional POS 11 practice terms from an explicit private review index.

    Plan and county select a historical listing only. A listing witness is an
    unmodified source record supporting that listing's reference amount.
    Other terms from the biller may apply to different contracts or sites.
    No term establishes plan applicability. Each anonymous billing reference
    is local to this response. Each source term appears once per panel,
    network, biller, system and role. The ordered anchors list records every
    reference group and amount with its own same_group and listing_witness.
    Top-level flags mean any anchor matches. The scalar anchor_group and
    anchor_cents are populated only for a single anchor.
    """
    if (
        not re.fullmatch("[0-9]{5}[A-Z]{2}[0-9]{7}", plan_id)
        or not re.fullmatch("[0-9]{5}", county)
        or not re.fullmatch("[A-Z0-9]{5}", code)
        or not isinstance(modifiers, tuple)
        or any(
            not isinstance(m, str) or not re.fullmatch("[A-Z0-9]{2}", m)
            for m in modifiers
        )
    ):
        raise ValueError("Invalid practice lookup")
    path = Path(folder) / "report.json"
    _check(path, report_sha256)
    result = []
    refs = {}
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "240MB", "max_temp_directory_size": "0B"}
    ) as d:
        for k, meta in sorted(json.loads(path.read_bytes())["panels"].items()):
            if k[:2] != plan_id[5:7]:
                continue
            _tables(d, folder, k, meta)

            cur = d.execute(
                """with witnesses as (
       select plan_id,county,code,network,role,org,system,provider_group_id anchor_group,cents anchor_cents,
              reference,member,item,rate,price,version
       from result where plan_id=? and county=? and code=? and identity_status='exact'
     ), a as (
       select plan_id,county,code,network,role,org,system,
         list(struct_pack(anchor_group := anchor_group,anchor_cents := anchor_cents)
              order by anchor_group,anchor_cents) anchors
       from (select distinct plan_id,county,code,network,role,org,system,anchor_group,anchor_cents from witnesses)
       group by all
     )
     select distinct a.*,t.provider_group_id,t.labels,t.cents,t.terms,t.reference,t.member,t.item,t.rate,t.price,t.version,t.arrangement,
       t.status='unmodified' and exists (
         select 1 from witnesses w
         where w.org=a.org and w.code=a.code and w.system=a.system and w.network=a.network and w.role=a.role
           and w.anchor_group=t.provider_group_id and w.anchor_cents=t.cents
           and w.reference=t.reference and w.member=t.member and w.item=t.item
           and w.rate=t.rate and w.price=t.price and w.version is not distinct from t.version
       ) listing_witness
     from a join terms t using(org,code,system)
     where on_panel and status=? and coalesce(cast(t.terms->'billing_code_modifier' as varchar[]),[])=?::varchar[]
     order by all""",
                [
                    plan_id,
                    county,
                    code,
                    "modified" if modifiers else "unmodified",
                    list(modifiers),
                ],
            )
            fields = [x[0] for x in cur.description]
            for values in cur.fetchall():
                row = dict(zip(fields, values, strict=True))
                org = row.pop("org")
                t = json.loads(row.pop("terms"))
                if (
                    not isinstance(t["service_code"], list)
                    or "11" not in t["service_code"]
                    or t.get("additional_information") not in (None, "")
                    or t.get("billing_code_modifier", []) != list(modifiers)
                    or t["billing_class"] != "professional"
                    or t["negotiated_type"] != "negotiated"
                    or t["setting"] not in ("outpatient", "both")
                    or row["arrangement"] != "ffs"
                    or row["cents"] <= 0
                ):
                    raise ValueError("Unexpected practice scope")
                anchors = row["anchors"]
                for anchor in anchors:
                    anchor["same_group"] = (
                        anchor["anchor_group"] == row["provider_group_id"]
                    )
                    anchor["listing_witness"] = (
                        row["listing_witness"]
                        and anchor["same_group"]
                        and anchor["anchor_cents"] == row["cents"]
                    )
                row.update(
                    anchor_group=anchors[0]["anchor_group"]
                    if len(anchors) == 1
                    else None,
                    anchor_cents=anchors[0]["anchor_cents"]
                    if len(anchors) == 1
                    else None,
                    same_group=any(a["same_group"] for a in anchors),
                    panel=k,
                    source_sha=meta["source"],
                    snapshot=meta["date"],
                    billing_reference=refs.setdefault(org, len(refs) + 1),
                    modifiers=modifiers,
                    places=t["service_code"],
                    expiry=t["expiration_date"],
                    setting=t["setting"],
                    basis=t["negotiated_type"],
                    billing_class=t["billing_class"],
                    time_scope="historical",
                    service_site="unverified",
                    participation_confirmed=False,
                    patient_estimate=False,
                    plan_scope="historical listing only"
                    if row["listing_witness"]
                    else "unassigned group term",
                )
                result.append(row)
    return result
