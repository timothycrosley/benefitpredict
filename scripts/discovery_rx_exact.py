"""One read per pinned issuer drug file. Retain only explicit parent-year records."""

import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

from scripts.discovery_rates import require
from scripts.wa_storage import ROOT

FLAGS = ("prior_authorization", "step_therapy", "quantity_limit")
TIERS = {
    "ZERO-COST-SHARE-PREVENTIVE",
    "PREFERRED-GENERIC",
    "NON-PREFERRED-GENERIC",
    "GENERIC",
    "PREFERRED-BRAND",
    "NON-PREFERRED-BRAND",
    "SPECIALTY",
    "PREFERRED-SPECIALTY",
    "NON-PREFERRED-SPECIALTY",
}
PINS = {
    "NM": (
        "rx-eb17c54f83f99c5c",
        "cc0704d8db65da1c1141b288009edb994e160f2e0bf9bb464ac01bb7b355bbca",
        "https://www.bcbsnm.com/aca-json/nm/drugs_nm-1.json",
        "75605NM039",
        [72, 78, 79, 119, 142, 151, 243, 244],
    ),
    "WA": (
        "drug-7c98c4f84319c9a5",
        "358ebb2cd11e99bfa6c100b0e1b6eda97bcfdc6fc67e9341bbe848d5764a50b3",
        "https://api.centene.com/ambetter/reference/drugs-AMB-WA.json",
        "61836WA005",
        [8, 16, 17, 18, 22, 23, 36, 37, 38],
    ),
}


def audit(rows, ids):
    counts = Counter()
    notes = defaultdict(list)
    tiers = Counter()
    flags = Counter()
    dates = Counter()
    by_plan = {pid: Counter() for pid in sorted(ids)}
    exact = {}
    selected = {}
    seen = Counter(d.get("rxnorm_id") for d in rows)
    for j, d in enumerate(rows):
        rx = d.get("rxnorm_id")
        tag = rx or f"missing-{j}"
        dates[str(d.get("last_updated_on"))] += 1
        matches = defaultdict(list)
        bad = False
        for a in d["plans"]:
            counts["links"] += 1
            years = a.get("years")
            if (
                not isinstance(years, list)
                or not years
                or any(type(y) != int for y in years)
            ):
                bad = True
                continue
            if 2027 not in years:
                counts["other_year"] += 1
                continue
            pid = a["plan_id"]
            if pid not in ids or a["plan_id_type"] != "HIOS-PLAN-ID":
                counts["out_of_scope"] += 1
                bad = True
                continue
            by_plan[pid]["present"] += 1
            if "drug_tier" not in a:
                by_plan[pid]["omitted_tier"] += 1
            if set(a) - {"drug_tier"} != {
                "years",
                "plan_id",
                "plan_id_type",
                *FLAGS,
            } or any(type(a.get(k)) != bool for k in FLAGS):
                bad = True
                continue
            matches[pid].append((a.get("drug_tier"), *(a[k] for k in FLAGS)))
        terms = {t for v in matches.values() for t in v}
        distinct = {v[0] for v in terms}
        tiers.update(t if t is not None else "(missing)" for t in distinct)
        reasons = {
            "bad_record": bad
            or set(d) - {"drug_name", "rxnorm_id", "plans", "last_updated_on"}
            or not str(d.get("drug_name") or "").strip(),
            "invalid_id": not isinstance(rx, str)
            or not re.fullmatch("[1-9][0-9]*", rx),
            "repeated_id": seen[rx] > 1,
            "no_target": not matches,
            "partial": bool(matches) and set(matches) != ids,
            "duplicate": any(len(v) > 1 for v in matches.values()),
            "tier_conflict": len(distinct - {None}) > 1,
            "missing_tier": None in distinct,
            "flag_conflict": len({v[1:] for v in terms}) > 1,
            "medical": any("MEDICAL" in str(x) for x in distinct),
            "other_tier": any(
                x is not None and x not in TIERS and "MEDICAL" not in str(x)
                for x in distinct
            ),
        }
        if not any(
            reasons[k]
            for k in (
                "bad_record",
                "invalid_id",
                "repeated_id",
                "no_target",
                "duplicate",
                "medical",
                "flag_conflict",
                "tier_conflict",
            )
        ):
            within = {}
            for pid, [value] in matches.items():
                if not value[0]:
                    continue
                within[pid] = value
                by_plan[pid]["literal_terms"] += 1
                by_plan[pid].update(k for i, k in enumerate(FLAGS, 1) if value[i])
            if within:
                exact[rx] = within
        for k, v in reasons.items():
            if v:
                notes[k].append(tag)
        if any(reasons.values()):
            continue
        [term] = terms
        selected[rx] = term
        flags.update(k for i, k in enumerate(FLAGS, 1) if term[i])
    return {
        "rows": len(rows),
        "per_parent": by_plan,
        "publisher_terms": exact,
        "inputs": counts,
        "ids": sorted(ids),
        "update_fields": dates,
        "tiers_seen": tiers,
        "flags": flags,
        "held": dict(notes),
        "held_counts": {k: len(v) for k, v in notes.items()},
        "retained": len(selected),
        "same_across_parents": selected,
    }


if __name__ == "__main__":
    os.umask(0o077)
    for state, (f, sha, url, prod, ends) in PINS.items():
        raw = (ROOT / "raw/parity20" / f).read_bytes()
        require(hashlib.sha256(raw).hexdigest() == sha, "Drug source drift")
        result = audit(json.loads(raw), {f"{prod}{n:04d}" for n in ends})
        result.update(
            source=url,
            digest=sha,
            checked="2026-12-25",
            flags_order=FLAGS,
            limitations="2027 parent IDs only. No CSR, clinical recommendation, guaranteed availability, price or benefit inference. Retrieval date unknown.",
        )
        path = Path("build") / f"rx-audit-{state}.json"
        with path.open("x") as fp:
            json.dump(result, fp, sort_keys=True, indent=2)
        print(
            state,
            hashlib.sha256(path.read_bytes()).hexdigest(),
            {
                k: v
                for k, v in result.items()
                if k
                not in {
                    "held",
                    "same_across_parents",
                    "limitations",
                    "ids",
                    "publisher_terms",
                    "per_parent",
                }
            },
        )
