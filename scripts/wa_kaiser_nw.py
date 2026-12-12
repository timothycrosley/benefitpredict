"""Load only the Northwest commercial file linked to Washington individual HIOS IDs."""
import datetime
import httpx
from benefitpredict.carriers.kaiser import KP_PRICING_BASE, KP_HEADERS
from benefitpredict.regions.wa.king.services import all_codes
from benefitpredict.warehouse import download_mrf, get_parquet_dir, get_raw_dir


def discover(client, month):
    listing = client.get(f"{KP_PRICING_BASE}/{month:%Y-%m}_List.txt")
    listing.raise_for_status()
    paths = {line.split()[0] for line in listing.text.splitlines() if line.startswith("/nw/")}
    index = f"/nw/{month:%Y-%m-01}_KFHP-NW_index.json"
    if index not in paths:
        raise ValueError("Check the current Kaiser Northwest rate index")
    response = client.get(KP_PRICING_BASE + index)
    response.raise_for_status()
    files = set()
    ids = set()
    for group in response.json()["reporting_structure"]:
        plans = {p["plan_id"] for p in group["reporting_plans"]
                 if p["plan_market_type"].lower() == "individual" and p["plan_id"].startswith("23371WA")}
        if plans:
            ids.update(plans)
            files.update(f["location"] for f in group["in_network_files"])
    if len(files) != 1 or not files <= {KP_PRICING_BASE + p for p in paths if p.endswith(".zip")}:
        raise ValueError("Review changed Kaiser Northwest networks")
    return files.pop(), ids


if __name__ == "__main__":
    from benefitpredict.warehouse import run_rust_ingest
    import json
    with httpx.Client(timeout=60, follow_redirects=True, headers=KP_HEADERS) as client:
        url, ids = discover(client, datetime.date.today())
    path = download_mrf(url, get_raw_dir() / "kaiser_nw" / url.split("/")[-1])
    folder = get_parquet_dir() / "wa_kaiser_nw"
    meta = run_rust_ingest(path, folder, codes=all_codes())
    if not all(meta[key] for key in ("rate_rows", "provider_rows", "rate_provider_rows")):
        raise ValueError("Review empty Kaiser Northwest rate data")
    print(meta)
    (folder / "plans.json").write_text(json.dumps(sorted(ids)))
