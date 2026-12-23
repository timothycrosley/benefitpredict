"""Verify an immutable state candidate and optionally distribute that exact snapshot.

Run with DuckDB, boto3 and huggingface_hub. The shared public WA repository,
Pages and existing R2 objects are never replaced.
"""

import argparse
import hashlib
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scripts.national_release import CANDIDATES, hashfile
from scripts.national_verify import require, verify
from scripts.r2_publish import BUCKET, client
from scripts.wa_storage import reservation

REPO = "benefitpredict/rates-staging"
CARD = """# BenefitPredict Marketplace practice prices

December 20, 2026 snapshot. These state files contain individual billing units for a selection of common services. Prices come from public insurer Transparency in Coverage disclosures. Plans come from CMS Marketplace public use files and state exchange catalogs. Provider practice locations use the December CMS NPPES registry and Census ZIP area relationships. County assignments are approximate. Ambiguous ZIP areas are omitted.

Join prices to providers using county and provider_id. Join plans to prices using county and network. County is five-digit FIPS. Use the associated Marketplace catalog and ordinal to retrieve premium bands, plan benefits, ZIP restrictions and exceptions. A rate's snapshot is the insurer disclosure date. It does not establish a plan-year price guarantee. Exact matches identify a plan in the source inventory. Network-name matches are inferred. A single mapped network does not certify provider participation. Shared files have unverified provider scope. Missing data are unknown.

Cents are reported separately for negotiated, fee schedule and derived amounts. The service role, equipment modifier and billing unit matter. These are practice-level summaries and exclude many services, locations and plans. They are not patient bills or guarantees of coverage. Confirm plan terms and the provider network before care.

CPT is a registered trademark of the American Medical Association. BenefitPredict labels and structure are licensed under CC BY 4.0. Source materials retain their original terms.
"""


def upload(path, stats):
    from botocore.exceptions import ClientError
    from huggingface_hub import CommitOperationAdd, HfApi, hf_hub_download

    subprocess.run([sys.executable, "scripts/check_pages.py"], check=True)
    prefix = (
        "releases/marketplace-prices-2026.12.20."
        + path.parent.name
        + "/"
        + path.name
        + "/"
    )
    files = {
        name + ".parquet": (path / (name + ".parquet")).read_bytes()
        for name in ("plans", "prices", "providers")
    }
    files["README.md"] = CARD.encode()
    files["snapshot.json"] = json.dumps(
        {
            "counts": stats,
            "website": prefix,
            "sha256": {
                k: hashlib.sha256(body).hexdigest() for k, body in files.items()
            },
        },
        sort_keys=True,
    ).encode()
    api = HfApi(token=True)
    info = api.dataset_info(REPO)
    require(info.private, "staging must be private")
    revision = info.sha
    if not any(f.rfilename.startswith(prefix) for f in info.siblings):
        revision = api.create_commit(
            repo_type="dataset",
            repo_id=REPO,
            parent_commit=revision,
            commit_message="Stage checked " + path.name + " practice price dataset",
            operations=[
                CommitOperationAdd(path_in_repo=prefix + k, path_or_fileobj=body)
                for k, body in files.items()
            ],
        ).oid
    for k, body in files.items():
        remote = hf_hub_download(
            REPO,
            prefix + k,
            repo_type="dataset",
            revision=revision,
            token=True,
            cache_dir=str(CANDIDATES / "verification-cache"),
        )
        require(Path(remote).read_bytes() == body, "HF read-back " + k)
    print("Verified private staging", revision, prefix, flush=True)
    web = path / "web"
    index = json.loads((web / "index.json").read_bytes())
    c = client()

    def put(key, body):
        try:
            c.put_object(
                Bucket=BUCKET,
                Key=prefix + key,
                Body=body,
                IfNoneMatch="*",
                ContentType="application/gzip"
                if key.endswith(".gz")
                else "application/json",
                CacheControl="public, max-age=31536000, immutable",
            )
        except ClientError as exc:
            if exc.response["ResponseMetadata"]["HTTPStatusCode"] != 412:
                raise
        require(
            c.get_object(Bucket=BUCKET, Key=prefix + key)["Body"].read() == body,
            "R2 read-back " + key,
        )

    def ship(entry):
        stem, (_, expected) = entry
        key = stem + ".json.gz"
        body = (web / key).read_bytes()
        require(hashlib.sha256(body).hexdigest() == expected, key + " changed")
        put(key, body)

    entries = {**index["tables"], **index["codes"]}
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(ship, entries.items()))
    put("index.json", (web / "index.json").read_bytes())
    print("Verified R2", len(entries) + 1, prefix, flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("path", type=Path)
    cli.add_argument("--upload", action="store_true")
    args = cli.parse_args()
    with reservation(10_000_000_000, packaging=True):
        path = args.path

        def snapshot():
            return {f: hashfile(f) for f in path.rglob("*") if f.is_file()}

        require(
            path.parent.parent == CANDIDATES and path == path.resolve(),
            "candidate path",
        )
        before = snapshot()
        stats = verify(path)
        print(stats, flush=True)
        print(
            "Size relative to 60 MB compact WA build",
            stats["parquet_bytes"] / 60_000_000,
            flush=True,
        )
        if args.upload:
            require(snapshot() == before, "candidate changed during verification")
            upload(path, stats)


if __name__ == "__main__":
    main()
