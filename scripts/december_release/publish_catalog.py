import hashlib
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from botocore.exceptions import ClientError
from huggingface_hub import CommitOperationAdd, HfApi, hf_hub_download

from scripts.r2_publish import BUCKET, client
from scripts.wa_storage import reservation

ver = "marketplace-2026.12.20.1"
base = Path("/mnt/benefitpredict/staging") / ver
repo = "benefitpredict/rates-staging"


def publish():
    subprocess.run(["python3", "scripts/check_pages.py"], check=True)
    idx = base / "index.json"
    states = json.loads(idx.read_bytes())["states"]
    if set(states) != set(json.loads(Path("site/us/data/states.json").read_bytes())) - {
        "WA"
    }:
        raise ValueError()
    files = {"index.json": idx}
    web = []
    for s, r in states.items():
        for name in ("catalog.json.gz", "catalog.parquet", "counties.json"):
            key = s + "/" + name
            path = base / key
            if hashlib.sha256(path.read_bytes()).hexdigest() != r["sha256"][name]:
                raise ValueError(key)
            if name.endswith(".gz"):
                web.append(key)
            else:
                files[key] = path
    card = base / "README.md"
    card.write_text("""# BenefitPredict Marketplace catalogs

December 20, 2026. This extract preserves the BenefitPredict nationwide calculator catalogs from CMS Marketplace public use files and state exchanges. Washington has a separate release. Each state folder contains a Parquet table with one plan per catalog and ordinal. The counties file maps FIPS to county, rating area and base catalog key. For 2027 supplements use the state abbreviation followed by 27 and a slash and FIPS. Preserve plan ZIP restrictions, area maps and year. Monthly premiums are in cents, benefit amounts in dollars. A missing value is unknown. Some states only have 2026 catalogs. These files make no provider, negotiated price or enrollment claims. Transparency in Coverage rates are handled separately.

BenefitPredict labels and structure are licensed under CC BY 4.0. Source materials retain their original terms. CPT is a registered trademark of the American Medical Association.
""")
    files["README.md"] = card
    api = HfApi(token=True)
    d = api.dataset_info(repo)
    if not d.private:
        raise ValueError("wrong visibility")
    prefix = "releases/" + ver + "/"
    if not any(f.rfilename.startswith(prefix) for f in d.siblings):
        rev = api.create_commit(
            repo_id=repo,
            repo_type="dataset",
            parent_commit=d.sha,
            commit_message="Stage verified county catalogs for 49 states and DC",
            operations=[
                CommitOperationAdd(path_in_repo=prefix + k, path_or_fileobj=p)
                for k, p in files.items()
            ],
        ).oid
    else:
        rev = d.sha
    print("HF revision", rev, flush=True)

    def verify(k):
        got = hf_hub_download(
            repo,
            prefix + k,
            repo_type="dataset",
            revision=rev,
            token=True,
            cache_dir=str(base / "verify"),
        )
        if Path(got).read_bytes() != files[k].read_bytes():
            raise ValueError(k)

    with ThreadPoolExecutor(5) as pool:
        list(pool.map(verify, files))
    print("HF verified", len(files), flush=True)
    c = client()

    def put(k):
        key = prefix + k
        body = (base / k).read_bytes()
        try:
            c.put_object(
                Bucket=BUCKET,
                Key=key,
                Body=body,
                ContentType="application/gzip"
                if k.endswith("gz")
                else "application/json",
                CacheControl="public, max-age=31536000, immutable",
                IfNoneMatch="*",
            )
        except ClientError as e:
            if e.response["ResponseMetadata"]["HTTPStatusCode"] != 412:
                raise
        if c.get_object(Bucket=BUCKET, Key=key)["Body"].read() != body:
            raise ValueError(key)

    with ThreadPoolExecutor(5) as pool:
        list(pool.map(put, web))
    put("index.json")
    print("R2 verified", len(web) + 1, flush=True)


def main():
    if "--upload" not in sys.argv:
        raise SystemExit("Publishing requires explicit approval and --upload")
    with reservation(5_000_000_000, packaging=True):
        publish()


if __name__ == "__main__":
    main()
