"""Promote the reviewed December tables into benefitpredict/rates without exposing staging history."""

import argparse
import hashlib
import json
from pathlib import Path

from scripts.national_coverage import CACHE
from scripts.national_public_check import BUNDLE, MEDICAID, audit
from scripts.national_release import CANDIDATES, DEST, VERSION
from scripts.national_verify import require
from scripts.wa_storage import ROOT, reservation

STAGING = "benefitpredict/rates-staging"
PUBLIC = "benefitpredict/rates"
STAGED_REV = "c6e1115c208e7e0580dae1f0e71830080c5e1045"
PUBLIC_BASE = "e30085133f7d2309e1c17370f58b3d9579bc2f67"
MARKET_TABLES = ("plans", "providers", "prices", "catalog")


def digest(body):
    return hashlib.sha256(body).hexdigest()


def match(body, remote):
    """Use Git blob IDs for ordinary files and content digests for LFS."""
    if remote.size != len(body):
        return False
    if remote.lfs:
        return remote.lfs.sha256 == digest(body)
    blob = b"blob " + str(len(body)).encode() + b"\0" + body
    return hashlib.sha1(blob).hexdigest() == remote.blob_id


def inventory(info):
    return {item.rfilename: item for item in info.siblings}


def files(staging, report):
    """Select exact filenames and snapshot digests, never a staging tree or history."""
    payload = {}

    def add(public, remote, path):
        require(not public.startswith("WA/") and public not in payload, public)
        body = path.read_bytes()
        require(match(body, staging[remote]), "staged bytes differ " + public)
        payload[public] = body

    bundle = Path("build/national-handoff.json")
    add(
        "marketplace/bundle.json",
        f"releases/marketplace-bundle-2026.12.20.{BUNDLE[:16]}/index.json",
        bundle,
    )
    require(digest(payload["marketplace/bundle.json"]) == BUNDLE, "bundle changed")
    manifest = json.loads(payload["marketplace/bundle.json"])
    catalog_prefix = "releases/" + VERSION + "/"
    for name in ("index.json", "README.md"):
        add("marketplace/" + name, catalog_prefix + name, DEST / name)
    refs = json.loads(Path("build/national-release-map.json").read_bytes())["states"]
    require(set(report["markets"]) == set(manifest["states"]), "verified market list")
    for state, entry in manifest["states"].items():
        folder = state + "/"
        for name in ("catalog.parquet", "counties.json"):
            add(folder + name, catalog_prefix + folder + name, DEST / state / name)
        remote = entry["prices"].removesuffix("index.json")
        candidate = CANDIDATES / entry["sha256"][:16] / state
        cached = CACHE / refs[state]["private_revision"] / remote
        for name in (
            "plans.parquet",
            "providers.parquet",
            "prices.parquet",
            "snapshot.json",
            "README.md",
        ):
            path = (candidate if name.endswith(".parquet") else cached) / name
            add(folder + name, remote + name, path)
        snapshot = json.loads(payload[folder + "snapshot.json"])
        require(snapshot["counts"] == report["markets"][state], state + " receipt")
        for name, sha in snapshot["sha256"].items():
            require(digest(payload[folder + name]) == sha, state + " snapshot")
    for name in ("directory.json", "directory.parquet"):
        add(
            "medicaid/" + name,
            f"candidates/{MEDICAID}/{name}",
            ROOT / "staging" / MEDICAID / name,
        )
    require(len(payload) == 355, "incomplete public file list")
    return payload


def marketplace_configs(states):
    """Give each state table its own preview. States are not train/test splits."""
    return [
        {
            "config_name": f"{state.lower()}_{table}",
            "data_files": f"{state}/{table}.parquet",
        }
        for state in sorted(states)
        for table in MARKET_TABLES
    ]


def card(previous, states):
    import yaml
    from huggingface_hub import DatasetCard

    _, metadata, body = previous.decode().split("---", 2)
    config = yaml.safe_load(metadata)
    config["pretty_name"] = "BenefitPredict US Marketplace rates and Medicaid directory"
    config["tags"] = [
        "healthcare",
        "price-transparency",
        "health-insurance",
        "medicaid",
    ]
    config["configs"].extend(marketplace_configs(states))
    config["configs"].append(
        {
            "config_name": "medicaid_directory",
            "data_files": "medicaid/directory.parquet",
        }
    )
    intro = Path("docs/rates-dataset.md").read_text()
    title = "# BenefitPredict Washington rates"
    require(body.strip().startswith(title), "unexpected Washington card")
    wa = body.strip().removeprefix(title).replace("\n## ", "\n### ")
    text = (
        "---\n"
        + yaml.safe_dump(config, sort_keys=False)
        + "---\n"
        + intro.rstrip()
        + "\n\n## Washington rates"
        + wa
        + "\n"
    )
    configs = DatasetCard(text).data.configs
    require(
        len(configs) == len({item["config_name"] for item in configs}) == 204,
        "viewer configuration",
    )
    return text.encode()


def check_public(info, payload, previous):
    remote = inventory(info)
    require(not info.private and not info.gated, "public access")
    require(set(remote) == set(payload) | set(previous), "public inventory")
    for path, body in payload.items():
        require(match(body, remote[path]), "published content " + path)
    for path, old in previous.items():
        if path != "README.md":
            require(
                remote[path].blob_id == old.blob_id, "changed existing file " + path
            )


def main():
    from huggingface_hub import CommitOperationAdd, HfApi, hf_hub_url
    from huggingface_hub.utils import get_session

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--upload", action="store_true", help="Publish approved files in one commit"
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Compare the current public release to staging",
    )
    args = parser.parse_args()
    require(not (args.upload and args.verify), "choose upload or verify")
    api = HfApi(token=True)
    anonymous = HfApi(token=False)
    stage = api.dataset_info(STAGING, revision=STAGED_REV, files_metadata=True)
    require(stage.private and stage.sha == STAGED_REV, "staging identity")
    base = anonymous.dataset_info(PUBLIC, revision=PUBLIC_BASE, files_metadata=True)
    require(
        not base.private and not base.gated and base.sha == PUBLIC_BASE, "public base"
    )
    previous = inventory(base)
    url = hf_hub_url(PUBLIC, "README.md", repo_type="dataset", revision=PUBLIC_BASE)
    old = get_session().get(url, follow_redirects=True)
    old.raise_for_status()
    require(match(old.content, previous["README.md"]), "Washington card")
    with reservation(2_000_000_000, packaging=True):
        report = audit()
        payload = files(inventory(stage), report)
        payload["README.md"] = card(old.content, report["markets"])
    print(
        "Checked files",
        len(payload),
        "bytes",
        sum(map(len, payload.values())),
        flush=True,
    )
    head = anonymous.dataset_info(PUBLIC, files_metadata=True)
    if args.verify:
        check_public(head, payload, previous)
        print("Public release verified", head.sha)
        return
    require(head.sha == PUBLIC_BASE, "unexpected public HEAD")
    require(
        (set(previous) & set(payload)) == {"README.md"}, "would overwrite existing data"
    )
    if not args.upload:
        return
    result = api.create_commit(
        repo_id=PUBLIC,
        repo_type="dataset",
        parent_commit=PUBLIC_BASE,
        operations=[
            CommitOperationAdd(path_in_repo=key, path_or_fileobj=body)
            for key, body in payload.items()
        ],
        commit_message="Publish December Marketplace catalogs and practice prices for 49 states and DC, plus Medicaid references",
    )
    print("Published", result.oid, flush=True)
    check_public(
        anonymous.dataset_info(PUBLIC, revision=result.oid, files_metadata=True),
        payload,
        previous,
    )
    print("Public release verified", result.oid)


if __name__ == "__main__":
    main()
