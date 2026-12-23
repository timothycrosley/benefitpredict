"""One-time final readback, immutable manifest, and handoff audit."""

import hashlib
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb
from botocore.exceptions import ClientError
from huggingface_hub import CommitOperationAdd, HfApi, hf_hub_download

from scripts.national_coverage import CACHE, receipts
from scripts.national_pipeline import BASE, OUT, groups, queue
from scripts.national_publish import REPO
from scripts.national_release import CANDIDATES, DEST, VERSION, encode, hashfile
from scripts.national_repair import UNATTRIBUTED
from scripts.national_verify import require
from scripts.r2_publish import BUCKET, client
from scripts.wa_storage import reservation


def run():
    subprocess.run([sys.executable, "scripts/check_pages.py"], check=True)
    idx = DEST / "index.json"
    catalog = json.loads(idx.read_bytes())["states"]
    expected = set(json.loads(Path("site/us/data/states.json").read_bytes())) - {"WA"}
    released = receipts(catalog)
    require(
        set(released) == set(catalog) == expected and len(expected) == 50, "state scope"
    )
    jobs = dict(groups())
    require(set(jobs) == expected, "state job scope")
    all_jobs = list(queue())
    require(
        len(all_jobs) == len({h for s, h, p, n in all_jobs}) == 12363, "input count"
    )
    for s, h, p, n in all_jobs:
        base = OUT / h
        meta = json.loads((base / "meta.json").read_bytes())
        require(
            meta["rate_rows"] > 0
            and all(
                (base / (k + ".parquet")).stat().st_size > 0
                for k in ("rates", "providers", "rate_providers")
            ),
            h,
        )
    print("Checked normalized inventory", len(all_jobs), flush=True)
    manifest = {
        "as_of": "2026-12-20",
        "catalog": "releases/" + VERSION + "/index.json",
        "catalog_sha256": hashfile(idx),
        "states": {},
        "notes": "Washington has a separate release. Match county, network and catalog year. Preserve ZIP restrictions. County schedules and network-name matches are inferred. Prices apply to individual billing units. Confirm provider participation and benefits. Missing amounts are unknown. CPT is a registered trademark of the American Medical Association.",
    }
    hf = {}
    r2 = {}
    cp = "releases/" + VERSION + "/"
    hf[cp + "index.json"] = r2[cp + "index.json"] = idx
    hf[cp + "README.md"] = DEST / "README.md"
    refs = json.loads(Path("build/national-release-map.json").read_bytes())["states"]
    db = duckdb.connect(config={"threads": 2, "max_temp_directory_size": "0GB"})
    public = set(Path("build/public-check20.log").read_text().splitlines())
    for st in catalog:
        path, prefix = released[st]
        require(
            all((BASE / st / (h + ".parquet")).is_file() for h in jobs[st]),
            st + " missing input",
        )
        for name, sha in catalog[st]["sha256"].items():
            f = DEST / st / name
            require(hashfile(f) == sha, st + name)
            (r2 if name.endswith(".gz") else hf)[cp + st + "/" + name] = f
        folder = path / "web"
        web = json.loads((folder / "index.json").read_bytes())
        for name in ["index.json"] + [
            k + ".json.gz" for k in [*web["tables"], *web["codes"]]
        ]:
            r2[prefix + name] = folder / name
        for k in (
            "index.json",
            ("99213" if "99213" in web["codes"] else min(web["codes"])) + ".json.gz",
        ):
            file = folder / k
            require(
                f"https://data.benefitpredict.org/{prefix}{k} 200 {file.stat().st_size} {hashfile(file)}"
                in public,
                st + " public check",
            )
        private = CACHE / refs[st]["private_revision"] / prefix
        for name in (
            "plans.parquet",
            "prices.parquet",
            "providers.parquet",
            "snapshot.json",
            "README.md",
        ):
            hf[prefix + name] = private / name
        require(
            db.execute(
                "select count(*) from read_parquet(?) where list_has_any(sources,?)",
                [str(path / "prices.parquet"), list(UNATTRIBUTED)],
            ).fetchone()[0]
            == 0,
            "Quarantined source",
        )
        years = db.execute(
            "select p.year,count(distinct p.plan_id),count(distinct p.county) from read_parquet(?) p semi join read_parquet(?) r using(network,county) group by 1 order by 1",
            [str(path / "plans.parquet"), str(path / "prices.parquet")],
        ).fetchall()
        manifest["states"][st] = {
            "catalog": cp + st + "/catalog.json.gz",
            "prices": prefix + "index.json",
            "sha256": hashfile(folder / "index.json"),
            "codes": len(web["codes"]),
            "priced_by_year": {
                str(y): {"plans": n, "counties": c} for y, n, c in years
            },
        }
    print("Checked state inputs, tables and public samples", len(released), flush=True)
    api = HfApi(token=True)
    info = api.dataset_info(REPO, files_metadata=True)
    require(info.private, "staging visibility")
    remote = {f.rfilename: f for f in info.siblings}
    for k, path in hf.items():
        data = path.read_bytes()
        f = remote[k]
        require(f.size == len(data), k)
        if f.lfs:
            require(f.lfs.sha256 == hashlib.sha256(data).hexdigest(), k)
        else:
            require(
                hashlib.sha1(
                    b"blob " + str(len(data)).encode() + b"\0" + data
                ).hexdigest()
                == f.blob_id,
                k,
            )
    print("Verified HF head", info.sha, len(hf), flush=True)
    c = client()

    def check(k):
        require(
            c.get_object(Bucket=BUCKET, Key=k)["Body"].read() == r2[k].read_bytes(), k
        )

    with ThreadPoolExecutor(8) as pool:
        for i, _ in enumerate(pool.map(check, r2), 1):
            if i % 500 == 0:
                print("R2 checked", i, flush=True)
    print("Verified R2 bodies", len(r2), flush=True)
    body = encode(manifest)
    key = (
        "releases/marketplace-bundle-2026.12.20."
        + hashlib.sha256(body).hexdigest()[:16]
        + "/index.json"
    )
    Path("build/national-handoff.json").write_bytes(body)
    if "--upload" not in sys.argv:
        return
    rev = info.sha
    if key not in remote:
        rev = api.create_commit(
            repo_type="dataset",
            repo_id=REPO,
            parent_commit=rev,
            commit_message="Index verified Marketplace state catalogs and practice price snapshots",
            operations=[CommitOperationAdd(path_in_repo=key, path_or_fileobj=body)],
        ).oid
    copy = hf_hub_download(
        REPO,
        key,
        repo_type="dataset",
        revision=rev,
        token=True,
        cache_dir=str(CANDIDATES / "verification-cache"),
    )
    require(Path(copy).read_bytes() == body, "HF manifest")
    try:
        c.put_object(
            Bucket=BUCKET,
            Key=key,
            Body=body,
            IfNoneMatch="*",
            ContentType="application/json",
            CacheControl="public, max-age=31536000, immutable",
        )
    except ClientError as exc:
        if exc.response["ResponseMetadata"]["HTTPStatusCode"] != 412:
            raise
    require(c.get_object(Bucket=BUCKET, Key=key)["Body"].read() == body, "R2 manifest")
    print("Verified manifest", key, rev, flush=True)


def main():
    with reservation(5000000000, packaging=True):
        run()


if __name__ == "__main__":
    main()
