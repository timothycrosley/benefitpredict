"""Index CMS away-from-home terms for the corresponding base catalogs only."""

import json
import sys
from collections import defaultdict
from pathlib import Path

if __package__:
    from .national import CMS, SITE, individual_variant, rows, save, sources
else:
    from national import CMS, SITE, individual_variant, rows, save, sources


def access(r, text):
    # Exact terms only. Some "national" plans expressly exclude routine care.
    issuer = r["issuerid"]
    if (
        issuer == "83761"
        and r["statecode"] == "GA"
        and text
        == "In-Network providers available in certain Tennessee counties that border Georgia. Verify participating providers at AlliantPlans.com"
    ):
        return "Tennessee border counties"
    if r["outofserviceareacoverage"] != "Yes":
        return ""
    if issuer == "38344" and text in {
        "If you're outside Alaska and Washington (the service area), covered services received from any provider licensed to provide the service will be paid "
        + prefix
        + "the out of network benefit level (except emergencies)."
        for prefix in ("", "at ")
    }:
        return "Washington service area"
    if r.get("nationalnetwork") != "Yes":
        return ""
    if (
        issuer == "80588"
        and text
        == "In-network coverage for emergency care; for out-of-area dependent children outside the network service area. In-network coverage for non-emergency care outside the State of Idaho."
    ):
        return "Non-emergency care outside Idaho"
    if r["plantype"] != "PPO":
        return ""
    if (
        issuer == "37160"
        and text
        == "Whenever a member obtains healthcare services outside of the service area, claims will be processed at the in-network level if visiting providers participating with the BlueCard PPO Network."
    ):
        return "Participating BlueCard PPO providers"
    if issuer == "46944" and text in {
        "If PPO provider is used, same benefits as PPO in service area apply. If non-PPO provider is used, member may be responsible for filing claims and out-of-network benefits would be applicable.",
        "If a PPO provider is used, same benefits as PPO in service area apply. If a non-PPO provider is used, member may be responsible for claims filing and out-of-network benefits would be applicable.",
        "If a PPO provider is used, same benefits as PPO in service area apply. If a non-PPO provider is used, member may be responsible for filing claims and out-of-network benefits would be applicable.",
        "If a PPO provider is used, same benefits as PPO in service area apply. If non-PPO provider is used, member may be responsible for filing claims and out-of-network benefits would be applicable.",
    }:
        return "Participating PPO providers"
    return ""


def build(cache, root=SITE):
    out = root / "travel"
    out.mkdir(exist_ok=True)
    markets = []
    years = json.loads((root / "data/states.json").read_bytes())
    for name, url in sources():
        federal = "plan-attributes" in name
        if not federal and not (url.startswith(CMS + "/files/zip/") and "puf" in name):
            continue
        year = 2027 if name == "plan-attributes-puf.zip" else 2026
        groups = defaultdict(dict)
        for r in rows(cache / name, "" if federal else "plans"):
            state = r["statecode"]
            if (
                state == "WA"
                or years[state][1] != year
                or (federal and year == 2026 and state != "OR")
                or not individual_variant(r)
            ):
                continue
            assert r["businessyear"] == str(year)
            text = " ".join(r["outofserviceareacoveragedescription"].split())
            if text.lower() in ("", "not applicable", "n/a", "none"):
                continue
            groups[state][r["planid"]] = (text, access(r, text))
        for state, plans in groups.items():
            key = state + str(year)
            assert key not in markets
            markets.append(key)
            terms = {v: i for i, v in enumerate(sorted(set(plans.values())))}
            save(
                out / (key + ".json"),
                {
                    "source": url,
                    "terms": list(terms),
                    "plans": {k: terms[v] for k, v in sorted(plans.items())},
                },
            )
    for path in out.glob("??20??.json"):
        if path.stem not in markets:
            path.unlink()
    (out / "markets.mjs").write_text(
        "export default " + json.dumps(sorted(markets)) + ";\n"
    )


if __name__ == "__main__":
    build(Path(sys.argv[1]))
