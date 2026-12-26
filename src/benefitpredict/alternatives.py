"""Private historical professional fee observations, separate from patient costs."""

import hashlib
import json
import re
from pathlib import Path

import duckdb

_REVIEW_SCOPE = """role_place and snapshot is not null and unknown=0
                and review!='expanded or new plan' and not patient_estimate and not displayable
                and time_scope='historical' and plan_scope='product inference' and service_site='unverified'
                and status in ('multiple observed amounts','billing identity only')"""

_ELIGIBLE = "plan_id=? and county=? and code=? and pos=? and " + _REVIEW_SCOPE


def _check(path, expected):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular evidence file")
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != expected:
            raise ValueError("Private evidence digest mismatch")


def historical_alternatives(
    folder: Path, *, report_sha256: str, plan_id: str, county: str, code: str, pos: str
) -> list[dict]:
    """Require a trusted private index digest. Return integer cents.

    County is a listing FIPS, not a service location. Each record preserves
    a separate anchor with its own original POS, expiry and source locator.
    Only the anchor has a listing evidence link. Peer amounts include the
    anchor and can represent different contracts. Their bounds describe
    observations, never intermediate prices or probabilities. Identity
    numbers distinguish billers within this response only. No provider
    participation or future applicability is implied.
    """
    if (
        not all(
            re.fullmatch(pattern, value)
            for pattern, value in (
                (r"[0-9]{5}[A-Z]{2}[0-9]{7}", plan_id),
                (r"[0-9]{5}", county),
                (r"[A-Z0-9]{5}", code),
                (r"[0-9]{2}", pos),
            )
        )
        or pos == "00"
    ):
        raise ValueError("Require plan ID, county FIPS, service code and explicit POS")
    folder = Path(folder)
    report = folder / "report.json"
    _check(report, report_sha256)
    meta = json.loads(report.read_bytes())
    rows = []
    billers = {}
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "320MB", "max_temp_directory_size": "0GB"}
    ) as db:
        for panel, source in sorted(meta.items()):
            if not re.fullmatch(r"[A-Z]{2}(?:-[A-Za-z0-9_-]+)?", panel):
                raise ValueError("Invalid panel")
            if panel[:2] != plan_id[5:7]:
                continue
            path = folder / (panel + ".parquet")
            _check(path, source["sha"])
            db.read_parquet(str(path)).create_view("observations", replace=True)
            cur = db.execute(
                f"""select panel,network,source_sha,provider_group_id,rate_group_id,
                plan_id,county,code,pos,role,org,npi,original_places,cents anchor_cents,
                raw_cents observed_cents,review,network_labels,
                snapshot,as_of directory_date,expires anchor_expiry,status,shared_label,
                different_prices,plan_scope,time_scope,service_site,patient_estimate
                from observations where {_ELIGIBLE}
                order by all""",
                [plan_id, county, code, pos],
            )
            fields = [col[0] for col in cur.description]
            for values in cur.fetchall():
                row = dict(zip(fields, values, strict=True))
                amounts = row["observed_cents"]
                org = row.pop("org")
                if (
                    not org
                    or not row["npi"]
                    or row["panel"] != panel
                    or row["network"] != source["network"]
                    or row["source_sha"] != source["source"]
                    or not amounts
                    or row["anchor_cents"] not in amounts
                    or amounts != sorted(set(amounts))
                    or amounts[0] <= 0
                    or (len(amounts) > 1)
                    != (row["status"] == "multiple observed amounts")
                ):
                    raise ValueError("Inconsistent historical evidence")
                row.update(
                    billing_reference=billers.setdefault(org, len(billers) + 1),
                    observed_bounds_cents=(amounts[0], amounts[-1]),
                    source_url=source["url"],
                    witness_sha256=source["raw"],
                    participation_confirmed=False,
                    peer_scope="same clinician, biller, code and POS across potentially different contracts",
                )
                rows.append(row)
    return rows


def historical_terms(
    folder: Path,
    *,
    report_sha256: str,
    contracts: Path,
    contracts_sha256: str,
    plan_id: str,
    county: str,
    code: str,
    pos: str,
    modifiers: tuple[str, ...] = (),
) -> list[dict]:
    """Return individual disclosed professional fee terms, including peer groups.

    The plan and county identify an unmodified historical research anchor.
    Peer groups and modified terms have no inferred plan or location assignment.
    An empty modifier tuple selects unmodified disclosures. Match modifier
    lists exactly, including order. A source group is not a contract ID.
    Never bill, quote patient costs or infer participation from these rows.
    """
    if not isinstance(modifiers, tuple) or not all(
        isinstance(m, str) and re.fullmatch("[0-9A-Z]{2}", m) for m in modifiers
    ):
        raise ValueError("Expected an ordered tuple of modifier codes")
    folder = Path(folder)
    contracts = Path(contracts)
    report = contracts / "report.json"
    _check(report, contracts_sha256)
    proof = json.loads(report.read_bytes())
    if proof["index"] != report_sha256:
        raise ValueError("Wrong historical index")
    anchors = historical_alternatives(
        folder,
        report_sha256=report_sha256,
        plan_id=plan_id,
        county=county,
        code=code,
        pos=pos,
    )
    meta = json.loads((folder / "report.json").read_bytes())
    output = []
    matched = set()
    expected = set()
    billers = {}
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "350MB", "max_temp_directory_size": "0GB"}
    ) as d:
        for panel in sorted({r["panel"] for r in anchors}):
            origin = meta[panel]
            sha = origin["source"]
            if not re.fullmatch("[a-f0-9]{64}", sha) or sha not in proof["sources"]:
                raise ValueError("Missing reference source")
            src = proof["sources"][sha]
            if src["witness"] != origin["raw"]:
                raise ValueError("Mismatched raw replay")
            path = contracts / (sha + ".parquet")
            _check(path, src["sha"])
            d.read_parquet(str(path)).create_view("t", replace=True)
            d.read_parquet(str(folder / (panel + ".parquet"))).create_view(
                "obs", replace=True
            )
            cur = d.execute(
                f"""with targets as (
                select distinct panel,npi,org,code,pos,role,network,raw_cents,
                    provider_group_id anchor_group,cents anchor_cents,
                    snapshot,as_of directory_date,network_labels,expires,original_places
                from obs where {_ELIGIBLE} and panel=?)
            select dense_rank() over (order by a.panel,a.npi,a.org,a.code,a.pos,a.role,a.network,a.raw_cents,a.anchor_group,a.anchor_cents,a.snapshot,a.directory_date,a.network_labels,a.expires,a.original_places) anchor_key,a.raw_cents,a.panel,a.org,a.npi,a.role,a.network,a.code,a.pos,a.anchor_group,a.anchor_cents,
                a.snapshot,a.directory_date,t.provider_group_id,t.network_names,t.cents,t.places,
                t.expiry_day,t.setting,t.version,t.code_type,t.billing_class,t.arrangement,t.basis,
                t.term_scope,t.item,t.rate,t.price,t.mods,
                t.provider_group_id=a.anchor_group and t.term_scope='unmodified' and
                  a.expires=t.expiry_day and a.anchor_cents=t.cents and
                  list_sort(a.network_labels)=list_sort(t.network_names) and
                  list_sort(string_split(a.original_places,','))=list_sort(t.places)
                  and t.setting='outpatient' as matches_anchor
            from targets a left join (select * from t where term_scope='unmodified' or (term_scope='modifier-specific' and cast(mods as varchar[])=?::varchar[])) t using(panel,npi,org,code,pos)
            order by all""",
                [plan_id, county, code, pos, panel, list(modifiers)],
            )
            fields = [x[0] for x in cur.description]
            for values in cur.fetchall():
                row = dict(zip(fields, values, strict=True))
                org = row.pop("org")
                raw_mods = row.pop("mods")
                key = (panel, row.pop("anchor_key"))
                expected.add(key)
                amounts = row.pop("raw_cents")
                if row["term_scope"] is not None and (
                    row["billing_class"] != "professional"
                    or row["basis"] != "negotiated"
                    or row["arrangement"] != "ffs"
                    or row["code_type"] not in ("CPT", "HCPCS")
                    or row["setting"] not in ("outpatient", "both")
                    or not row["expiry_day"]
                    or row["expiry_day"].year < 2027
                    or not row["places"]
                    or pos not in row["places"]
                    or not row["cents"]
                    or row["cents"] < 0
                ):
                    raise ValueError("Wrong term scope")
                if (
                    row["term_scope"] == "unmodified"
                    and raw_mods
                    and json.loads(raw_mods) not in ([], None)
                ):
                    raise ValueError("Wrong term scope")
                if row["matches_anchor"]:
                    matched.add(key)
                if row["term_scope"] is None:
                    continue
                if row["term_scope"] == "unmodified":
                    if row["cents"] not in amounts:
                        raise ValueError("Unverified peer amount")
                    if modifiers:
                        continue
                if (
                    tuple((json.loads(raw_mods) if raw_mods else None) or ())
                    != modifiers
                    or pos not in row["places"]
                    or row["network"] != origin["network"]
                    or not row["cents"]
                    or row["cents"] < 0
                ):
                    raise ValueError("Wrong term scope")
                row.update(
                    billing_reference=billers.setdefault(org, len(billers) + 1),
                    modifiers=modifiers,
                    source_sha=sha,
                    source_url=origin["url"],
                    witness_sha256=src["witness"],
                    plan_id=plan_id,
                    county=county,
                    time_scope="historical",
                    service_site="unverified",
                    participation_confirmed=False,
                    plan_scope="product inference"
                    if row["matches_anchor"]
                    else "unassigned peer term",
                    patient_estimate=False,
                )
                output.append(row)
    if matched != expected:
        raise ValueError("Missing original group")
    return output
