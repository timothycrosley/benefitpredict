"""Update only the released price tables, directories, notes and website bundle in one commit."""

import argparse
import json
from pathlib import Path

from scripts.broad_publish import REPORT, public, sha
from scripts.broad_verify import AUDIT, candidate
from scripts.broad_web import WEB
from scripts.national_breadth import STAGE, WORK
from scripts.national_catalog import encode
from scripts.national_public import PUBLIC, STAGING, check_public, inventory, match
from scripts.national_verify import require
from scripts.national_release import hashfile
from scripts.wa_storage import reservation

BASE = "2877ba590e1c6fde083f5aea45184802f3109763"


def card(previous):
    from huggingface_hub import DatasetCard

    header, body = previous.decode().split("# BenefitPredict US health plan data\n", 1)
    _, wa = body.split("\n## Washington rates\n", 1)
    text = (
        header
        + Path("docs/rates-dataset.md").read_text().rstrip()
        + "\n\n## Washington rates\n"
        + wa
    )
    configs = DatasetCard(text).data.configs
    require(
        len(configs) == 204 and configs == DatasetCard(previous.decode()).data.configs,
        "dataset configurations",
    )
    return text.encode()


def files(manifest, prior, old_card):
    require(match(old_card, prior["README.md"]), "unexpected dataset card")
    root = json.loads(manifest)
    payload = {"README.md": card(old_card), "marketplace/bundle.json": manifest}
    for name in ("plans.parquet", "providers.parquet", "prices.parquet"):
        require(
            match((WORK / "published-WA" / name).read_bytes(), prior["WA/" + name]),
            "Washington " + name,
        )
    for state, entry in root["states"].items():
        prefix = state + "/"
        folder = STAGE / state
        require(
            state != "WA"
            and match(
                (folder / "plans.parquet").read_bytes(), prior[prefix + "plans.parquet"]
            ),
            "existing plans " + state,
        )
        for name in (
            "providers.parquet",
            "prices.parquet",
            "README.md",
            "snapshot.json",
        ):
            path = (folder if name.endswith(".parquet") else WEB / state) / name
            payload[prefix + name] = path.read_bytes()
        raw = payload[prefix + "snapshot.json"]
        require(
            (AUDIT / state).read_bytes() == encode([entry, sha(raw)]),
            "stale audit " + state,
        )
        snapshot = json.loads(raw)
        require(
            snapshot["state"] == state
            and snapshot["website"] + "index.json" == entry["prices"],
            "state release",
        )
        for name, checksum in snapshot["sha256"].items():
            if name != "plans.parquet":
                require(sha(payload[prefix + name]) == checksum, state + " " + name)
    require(
        len(payload) == 202 and payload.keys() <= prior.keys(), "unexpected inventory"
    )
    return payload


def r2_verified(body):
    from scripts.care_publish import active, check_public

    pin = active()
    require(pin["bundle"] == sha(body), "homepage bundle")
    for name, digest in pin["tables"].items():
        require(hashfile(WORK / "published-WA" / name) == digest, "homepage WA " + name)
    check_public(pin)
    require((REPORT / "bundle.json").read_bytes() == body, "R2 bundle")
    for state, entry in json.loads(body)["states"].items():
        require((REPORT / state).read_bytes() == encode(entry), "R2 receipt " + state)
    public(
        "releases/marketplace-bundle-2026.12.20." + sha(body)[:16] + "/index.json",
        sha(body),
    )


def main():
    from huggingface_hub import CommitOperationAdd, HfApi, hf_hub_url
    from huggingface_hub.utils import get_session

    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--upload", action="store_true")
    mode.add_argument("--verify", action="store_true")
    mode.add_argument(
        "--prepare",
        action="store_true",
        help="Transfer verified large files without committing",
    )
    args = cli.parse_args()
    anonymous = HfApi(token=False)
    api = HfApi(token=True)
    require(api.dataset_info(STAGING).private, "draft history must stay private")
    initial = anonymous.dataset_info(PUBLIC, revision=BASE, files_metadata=True)
    require(
        initial.sha == BASE and not initial.private and not initial.gated,
        "public baseline",
    )
    prior = inventory(initial)
    url = hf_hub_url(PUBLIC, "README.md", repo_type="dataset", revision=BASE)
    response = get_session().get(url, follow_redirects=True, timeout=40)
    response.raise_for_status()
    with reservation(5_000_000_000, packaging=True):
        body = candidate()
        if args.upload or args.verify:
            r2_verified(body)
        payload = files(body, prior, response.content)
        (AUDIT.parent / "card.md").write_bytes(payload["README.md"])
        previous = {k: v for k, v in prior.items() if k not in payload}
        print(
            "Checked",
            len(payload),
            "files",
            sum(map(len, payload.values())),
            "bytes",
            len(previous),
            "retained",
            flush=True,
        )
        head = anonymous.dataset_info(PUBLIC, files_metadata=True)
        if args.verify:
            check_public(head, payload, previous)
            print("Verified public release", head.sha)
            return
        require(head.sha == BASE, "public release already changed")
        ops = [
            CommitOperationAdd(path_in_repo=k, path_or_fileobj=v)
            for k, v in payload.items()
            if not match(v, prior[k])
        ]
        if args.prepare:
            api.preupload_lfs_files(
                repo_id=PUBLIC,
                repo_type="dataset",
                additions=[op for op in ops if op.path_in_repo.endswith(".parquet")],
            )
            print("Prepared Parquet files, no changes to the public revision")
        if not args.upload:
            return
        result = api.create_commit(
            repo_id=PUBLIC,
            repo_type="dataset",
            parent_commit=BASE,
            operations=ops,
            commit_message="Expand procedure pricing across 49 states and DC with Washington screening rules",
        )
        print("Published", result.oid, flush=True)
        check_public(
            anonymous.dataset_info(PUBLIC, revision=result.oid, files_metadata=True),
            payload,
            previous,
        )
        print("Verified public release", result.oid)


if __name__ == "__main__":
    main()
