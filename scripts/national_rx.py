"""Read reviewed, public CMS formulary endpoints and publish exact plan/year matches."""

import argparse
import gzip
import hashlib
import json
import shutil
import subprocess
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

US = Path(__file__).resolve().parents[1] / "site/us"
SANFORD_PHARMACIES = (
    "https://tools.sanfordhealthplan.com/json/JSON_Providers_SANHP_HIX.json"
)
SOURCES = Path(__file__).with_name("national_formularies.txt").read_text().splitlines()


SUPPLEMENT = (
    Path(__file__).with_name("national_supplement_rx.txt").read_text().splitlines()
)


SELECT = {
    url: url.replace("_drugs.json", "_plans.json")
    for url in SUPPLEMENT
    if url.startswith("https://ebu.intermountainhealthcare.org/")
}


def filename(cache, url):
    return cache / (
        url.split("/")[-1]
        if url.startswith("https://api.centene.com/")
        else hashlib.sha256(url.encode()).hexdigest()[:20] + ".json"
    )


PRIORITY_DIRECTORY = "https://priorityhealth.stylelabs.cloud/api/public/content/priority-health-providers-"


def copy_directory(stream, out, url):
    # Two Priority Health files use a lone 0xb5 for the spaces in this
    # address. Repair only that exact field. Leave other invalid bytes to
    # fail validation instead of guessing the encoding of the entire file.
    if url.startswith(PRIORITY_DIRECTORY):
        bad = b'"address":"6310\xb5ROTHWAY\xb5ST"'
        out.writelines(
            line.replace(bad, b'"address":"6310 ROTHWAY ST"') for line in stream
        )
    else:
        shutil.copyfileobj(stream, out, length=1024 * 1024)


def download(cache, url):
    path = filename(cache, url)
    directory = (
        cache.name == "providers"
        or url.startswith(
            (
                "https://providermrf.uhc.com/",
                "https://www.bcbsfl.com/DocumentLibrary/Providers/cms/Prime_Providers_",
                "https://www22.elevancehealth.com/cms/PROVIDERS_GA_",
                "https://assets.bcbsnc.com/assets/cms/data/providers-",
            )
        )
        or "/optumrx/providers/" in url
        or url == SANFORD_PHARMACIES
    )
    if path.exists() or (directory and path.with_suffix(".json.gz").exists()):
        return
    tmp = path.with_suffix(".download")
    cmd = [
        "curl",
        "-fsSL",
        "--proto",
        "=https",
        "--compressed",
        "--max-time",
        "1800" if directory else "650",
        "--max-filesize",
        "6500000000" if directory else "1350000000",
        url,
    ]
    if directory:
        # National provider networks can exceed 3 GB. All directory
        # readers stream gzip, so no uncompressed copy is needed.
        path = path.with_suffix(".json.gz")
        with (
            subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc,
            gzip.open(tmp, "wb", compresslevel=1) as out,
        ):
            copy_directory(proc.stdout, out, url)
        status = proc.returncode
    else:
        status = subprocess.run([*cmd, "-o", str(tmp)], check=False).returncode
    if status == 0:
        tmp.replace(path)
    else:
        tmp.unlink(missing_ok=True)
        print("Unavailable", url, flush=True)


def normalize(drug, entry):
    # Keep product strengths and formulations separate. Do not infer missing flags.
    name = " ".join(str(drug.get("drug_name") or "").split())
    if not name:
        return
    tier = str(entry.get("drug_tier") or "Tier unknown").replace("_", " ")
    flags = "".join(
        "1" if entry.get(k) is True else "0" if entry.get(k) is False else "?"
        for k in ("prior_authorization", "step_therapy", "quantity_limit")
    )
    code = str(drug.get("rxnorm_id") or "").strip()
    return (name, tier, flags, code if code.isdigit() else "")


def extract(path, plans, *, regence_idaho=False):
    if path.stat().st_size > 500_000_000:
        import ijson

        def stream():
            with path.open("rb") as f:
                yield from ijson.items(f, "item")

        data = stream()
    else:
        data = json.loads(path.read_bytes())
        if not isinstance(data, list):
            raise ValueError("Expected a drug list")
    result = defaultdict(set)
    for drug in data:
        if not isinstance(drug, dict):
            continue
        for entry in drug.get("plans") or []:
            if not isinstance(entry, dict):
                continue
            pid = entry.get("plan_id")
            year = plans.get(pid)
            if regence_idaho and str(pid).startswith("44648ID"):
                year = 2027
            if not year or not isinstance(entry.get("years"), list):
                continue
            if str(year) not in map(str, entry["years"]):
                continue
            value = normalize(drug, entry)
            if value:
                result[pid].add(value)
    return result


def check_sources(out, unavailable):
    # A missing cache entry or a temporary insurer outage must not silently
    # remove a published list. Only require sources used by the current index.
    if not unavailable:
        return
    keys = {
        key
        for path in out.glob("??.json")
        for key in json.loads(path.read_bytes()).values()
    }
    for key in keys:
        previous = json.loads((out / (key + ".json")).read_bytes())
        missing = unavailable.intersection(previous["sources"])
        if missing:
            raise ValueError(
                "Cannot replace published formulary without "
                + ", ".join(sorted(missing))
            )


def verify_select(cache, url, items):
    """Require the one-month schedule in the exchange file to agree with the reviewed member summary."""
    state = url.split("/")[-1][:2].upper()
    plans = {
        p["id"]: p
        for path in (US / "data" / (state + "27")).glob("*.json")
        for p in json.loads(path.read_bytes())["plans"]
        if p["issuer"] in ("SelectHealth", "Select Health")
    }
    if (
        len(plans) != {"ID": 37, "NV": 10, "CO": 22}[state]
        or items.keys() != plans.keys()
    ):
        raise ValueError("Check Select Health plan roster " + state)
    labels = [
        "ZERO-COST-SHARE-PREVENTIVE",
        "GENERIC",
        "PREFERRED-BRAND",
        "NON-PREFERRED-BRAND",
        "SPECIALTY",
    ]
    schedules = defaultdict(set)
    for plan in json.loads(filename(cache, SELECT[url]).read_bytes()):
        pid = plan["plan_id"]
        if pid not in plans or 2027 not in plan["years"]:
            continue
        tiers = plan["formulary"]
        if [r["drug_tier"] for r in tiers] != labels:
            raise ValueError(pid)
        charges = []
        for r in tiers:
            (retail,) = [
                q
                for q in r["cost_sharing"]
                if q["pharmacy_type"] == "1-MONTH-IN-NETWORK-RETAIL"
            ]
            amount, rate = retail["copay_amount"], retail["coinsurance_rate"]
            if amount and rate:
                raise ValueError(pid)
            charges.append(
                f"${amount:g}"
                if amount
                else f"{100 * rate:g}%"
                if rate
                else "No Charge"
            )
        schedules[pid].add(tuple(charges))
    for pid, p in plans.items():
        # The feed collapses both generic tiers into one and reports the higher charge.
        # Do not use it to price an individual generic when the two amounts differ.
        n = 6 if "Tier 6 drugs" in p["benefits"] else 5
        schedule = tuple(
            p["benefits"][f"Tier {i} drugs"].removesuffix(" after deductible")
            for i in [1, *range(n - 3, n + 1)]
        )
        if (
            schedule not in schedules[pid]
            or len(items[pid]) < 3500
            or {r[1] for r in items[pid]} != set(labels)
        ):
            raise ValueError("Review Select Health drug tiers " + pid)


def encode_list(values, sources, year, cache):
    # Union duplicate rows, keeping conflicting limits visible.
    if any(url.endswith(("482B2817", "B41ACF36")) for url in sources):
        if __package__:
            from . import national_coop_rx as coop
        else:
            import national_coop_rx as coop
        index = coop.guide(cache)
        records = [
            (n, coop.reconcile(index, n, t, f), code)
            for n, t, f, code in sorted(values)
        ]
        sources = {*sources, coop.PDF}
    else:
        records = [(n, (t, f), code) for n, t, f, code in sorted(values)]
    rules = sorted({r for _, r, _ in records})
    codes = {r: i for i, r in enumerate(rules)}
    rows = [[n, codes[r], code] for n, r, code in records]
    data = (
        json.dumps(
            {
                "rules": rules,
                "rows": rows,
                "sources": sorted(sources),
                "year": year,
            },
            separators=(",", ":"),
            ensure_ascii=False,
        )
        + "\n"
    )
    key = hashlib.sha256(data.encode()).hexdigest()[:16]
    return key, data


def verify_adaptive(url, plans, items):
    # Plan and formulary indexes are separate. Reject partial replacements
    # or an older year even if the endpoint still responds successfully.
    prefix, count, minimum = {
        "482B2817": ("38128ID", 11, 4300),
        "B41ACF36": ("32225MT", 13, 4300),
        "18D721E7": ("42261UT", 12, 4200),
    }[url[-8:]]
    expected = {
        pid for pid, year in plans.items() if pid.startswith(prefix) and year == 2027
    }
    if (
        len(expected) != count
        or items.keys() != expected
        or any(len(rows) < minimum for rows in items.values())
    ):
        raise ValueError("Review AdaptiveRx plan roster and year for " + prefix)


CAMBIA = {
    f"https://cms-machine-readable.cambiahealth.com/drugs{i}.json" for i in (1, 2)
}


def regence_common_list(grouped, links, local_ids):
    # Some Idaho filings have no HIOS key. Only share the issuer's list if
    # every plan in both current feeds agrees down to the individual flags.
    roster = {key for key in grouped if key.startswith("44648ID")}
    if len(roster) != 11 or len(local_ids) != 11:
        raise ValueError("Review Regence Idaho roster")
    common = grouped[min(roster)]
    if len(common) < 6000 or any(
        links[key] != CAMBIA or grouped[key] != common for key in roster
    ):
        raise ValueError("Review diverging Regence Idaho formularies")
    for key in roster:
        del grouped[key]
        del links[key]
    return common


def publish(cache, out, *, supplement=False):
    plans = {}
    idaho = set()
    for path in (US / "data").glob("??27/*.json" if supplement else "??/*.json"):
        if path.parent.name in ("CA27", "RI27", "VT27"):
            continue
        obj = json.loads(path.read_text())
        for p in obj["plans"]:
            if (
                path.parent.name == "ID27"
                and p["issuer"] == "Regence BlueShield of Idaho"
            ):
                if (
                    not p.get("localId")
                    or obj["year"] != 2027
                    or p["network"] not in {"ICON", "PREF"}
                ):
                    raise ValueError("Review Idaho plan identifiers")
                idaho.add(p["id"])
            if p.get("localId"):
                continue
            plans[p["id"]] = obj["year"]
    grouped = defaultdict(set)
    links = defaultdict(set)
    unavailable = set()
    for url in SUPPLEMENT if supplement else SOURCES:
        path = filename(cache, url)
        if not path.exists():
            unavailable.add(url)
            print("Missing", url, flush=True)
            continue
        try:
            items = extract(path, plans, regence_idaho=supplement and url in CAMBIA)
        except (ValueError, UnicodeError) as e:
            unavailable.add(url)
            print("Skipped", url, e, flush=True)
            continue
        if url.startswith("https://cbg.adaptiverx.com/web/json?key="):
            verify_adaptive(url, plans, items)
        if supplement and url in SELECT:
            verify_select(cache, url, items)
        if supplement and url.endswith("/62/308/drugs.json"):
            expected = {pid for pid in plans if pid.startswith("35107NV")}
            if (
                len(expected) != 16
                or items.keys() != expected
                or any(len(values) < 3300 for values in items.values())
            ):
                raise ValueError("Review incomplete CareSource Nevada formulary")
        for pid, values in items.items():
            grouped[pid].update(values)
            links[pid].add(url)
    if not supplement:
        nc = {
            pid
            for pid, year in plans.items()
            if pid.startswith("11512NC") and year == 2027
        }
        for pid in nc:
            if len(links[pid]) != 2 or len(grouped[pid]) < 4000:
                raise ValueError(
                    "Review incomplete Blue Cross NC drug files for " + pid
                )
    check_sources(out, unavailable)
    out.mkdir(exist_ok=True, parents=True)
    mapping = defaultdict(dict)
    files = set()
    if supplement and idaho:
        common = regence_common_list(grouped, links, idaho)
        key, data = encode_list(common, CAMBIA, 2027, cache)
        (out / (key + ".json")).write_text(data)
        files.add(key)
        mapping["ID"].update(dict.fromkeys(sorted(idaho), key))
    for pid, values in sorted(grouped.items()):
        key, data = encode_list(values, links[pid], plans[pid], cache)
        mapping[pid[5:7]][pid] = key
        if key not in files:
            (out / (key + ".json")).write_text(data)
            files.add(key)
    if __package__:
        from . import national_kaiser_rx
    else:
        import national_kaiser_rx
    files.update(national_kaiser_rx.add(cache, out, plans, mapping, supplement))
    if not supplement:
        if __package__:
            from . import (
                national_dean,
                national_fhcp,
                national_medica,
                national_medmutual,
                national_nh_rx,
                national_wellmark,
                national_wellsense,
            )
        else:
            import national_dean
            import national_fhcp
            import national_medica
            import national_medmutual
            import national_nh_rx
            import national_wellmark
            import national_wellsense
        files.update(national_nh_rx.add(cache, out, US, mapping["NH"]))
        files.update(national_medmutual.add(cache, out, US, mapping["OH"]))
        files.update(national_fhcp.add(cache, out, US, mapping["FL"]))
        files.update(national_medica.add(cache, out, US, mapping))
        files.update(national_dean.add(cache, out, US, mapping["WI"]))
        files.update(national_wellsense.add(cache, out, US, mapping["NH"]))
        files.update(national_wellmark.add(cache, out, US, mapping))
    if supplement:
        if __package__:
            from . import (
                national_bci_rx,
                national_carefirst_rx,
                national_colorado_rx,
                national_excellus,
                national_geisinger,
                national_healthfirst,
                national_ibx_rx,
                national_jefferson_rx,
                national_mvp_rx,
                national_nevada_rx,
                national_nj_rx,
                national_ri_rx,
                national_uhc_rx,
                national_upmc_rx,
                national_wellpoint_rx,
            )
        else:
            import national_bci_rx
            import national_carefirst_rx
            import national_colorado_rx
            import national_excellus
            import national_geisinger
            import national_healthfirst
            import national_ibx_rx
            import national_jefferson_rx
            import national_mvp_rx
            import national_nevada_rx
            import national_nj_rx
            import national_ri_rx
            import national_uhc_rx
            import national_upmc_rx
            import national_wellpoint_rx
        files.update(national_upmc_rx.add(cache, out, US, mapping["PA"]))
        files.update(national_geisinger.add(cache, out, US, mapping["PA"]))
        files.update(national_ibx_rx.add(cache, out, US, mapping["PA"]))
        files.update(national_jefferson_rx.add(cache, out, US, mapping["PA"]))
        files.update(national_bci_rx.add(cache, out, US, mapping["ID"]))
        files.update(national_carefirst_rx.add(cache, out, US, mapping))
        files.update(national_colorado_rx.add(cache, out, US, mapping["CO"]))
        files.update(national_uhc_rx.add(cache, out, US, mapping))
        files.update(national_healthfirst.add(cache, out, US, mapping["NY"]))
        files.update(national_excellus.add(cache, out, US, mapping["NY"]))
        files.update(national_mvp_rx.add(cache, out, US, mapping))
        files.update(national_nevada_rx.add(cache, out, US, mapping["NV"]))
        files.update(national_nj_rx.add(cache, out, US, mapping["NJ"]))
        files.update(national_ri_rx.add(cache, out, US, mapping["RI"]))
        files.update(national_wellpoint_rx.add(cache, out, US, mapping["MD"]))
    for state in {pid[5:7] for pid in plans} | mapping.keys():
        (out / (state + ".json")).write_text(
            json.dumps(mapping[state], separators=(",", ":")) + "\n"
        )
    if supplement:
        if __package__:
            from . import national_ca_rx
        else:
            import national_ca_rx

        mapping["CA"] = national_ca_rx.publish(cache, US, out)
        files.update(mapping["CA"].values())
    for path in out.glob("????????????????.json"):
        if path.stem not in files and all(c in "0123456789abcdef" for c in path.stem):
            path.unlink()
    print(
        sum(map(len, mapping.values())),
        "plans in",
        sum(bool(m) for m in mapping.values()),
        "states",
        len(files),
        "files",
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cache", type=Path)
    ap.add_argument("--out", type=Path, default=US / "rx")
    ap.add_argument("--download", action="store_true")
    args = ap.parse_args()
    if args.download:
        args.cache.mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(4) as pool:
            list(
                pool.map(
                    lambda url: download(args.cache, url),
                    sorted(set(SOURCES + SUPPLEMENT + list(SELECT.values()))),
                )
            )
    publish(args.cache, args.out)
    publish(args.cache, args.out / "2027", supplement=True)
