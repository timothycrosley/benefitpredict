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


def filename(cache, url):
    return cache / (
        url.split("/")[-1]
        if url.startswith("https://api.centene.com/")
        else hashlib.sha256(url.encode()).hexdigest()[:20] + ".json"
    )


def download(cache, url):
    path = filename(cache, url)
    directory = (
        url.startswith(
            (
                "https://providermrf.uhc.com/",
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
        # National pharmacy networks can exceed 3 GB. Both directory
        # readers stream gzip, so no uncompressed copy is needed.
        path = path.with_suffix(".json.gz")
        with (
            subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc,
            gzip.open(tmp, "wb", compresslevel=1) as out,
        ):
            shutil.copyfileobj(proc.stdout, out, length=1024 * 1024)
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


def extract(path, plans):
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
            if pid not in plans or not isinstance(entry.get("years"), list):
                continue
            if str(plans[pid]) not in map(str, entry["years"]):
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


def publish(cache, out, *, supplement=False):
    plans = {}
    for path in (US / "data").glob("??27/*.json" if supplement else "??/*.json"):
        if path.parent.name in ("CA27", "RI27", "VT27"):
            continue
        obj = json.loads(path.read_text())
        for p in obj["plans"]:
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
            items = extract(path, plans)
        except (ValueError, UnicodeError) as e:
            unavailable.add(url)
            print("Skipped", url, e, flush=True)
            continue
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
    for pid, values in sorted(grouped.items()):
        # Union duplicate rows, keeping conflicting limits visible.
        rules = sorted({(tier, flags) for _, tier, flags, _ in values})
        codes = {r: i for i, r in enumerate(rules)}
        rows = [[n, codes[t, f], code] for n, t, f, code in sorted(values)]
        data = (
            json.dumps(
                {
                    "rules": rules,
                    "rows": rows,
                    "sources": sorted(links[pid]),
                    "year": plans[pid],
                },
                separators=(",", ":"),
                ensure_ascii=False,
            )
            + "\n"
        )
        key = hashlib.sha256(data.encode()).hexdigest()[:16]
        mapping[pid[5:7]][pid] = key
        if key not in files:
            (out / (key + ".json")).write_text(data)
            files.add(key)
    if __package__:
        from . import national_kaiser_rx
    else:
        import national_kaiser_rx
    files.update(national_kaiser_rx.add(cache, out, plans, mapping, supplement))
    if supplement:
        if __package__:
            from . import national_colorado_rx, national_geisinger, national_uhc_rx
        else:
            import national_colorado_rx
            import national_geisinger
            import national_uhc_rx
        files.update(national_geisinger.add(cache, out, US, mapping["PA"]))
        files.update(national_colorado_rx.add(cache, out, US, mapping["CO"]))
        files.update(national_uhc_rx.add(cache, out, US, mapping))
    for state in {pid[5:7] for pid in plans}:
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
                    sorted(set(SOURCES + SUPPLEMENT)),
                )
            )
    publish(args.cache, args.out)
    publish(args.cache, args.out / "2027", supplement=True)
