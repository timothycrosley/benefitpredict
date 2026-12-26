"""Retained medical declarations, group labels and price terms for Ambetter states."""

import hashlib
import json
import subprocess
import sys
import tempfile
from compression import zstd
from pathlib import Path

import duckdb
import ijson

from scripts.marketplace_ambetter_ky import ENTITY, ORIGIN
from scripts.marketplace_bcbstx_rates import codes
from scripts.marketplace_billing import READER
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

# Filename date, actual disclosure date, raw SHA, practice extract and frozen catalog.
SOURCES = {
    "IL": [
        "2026-12-02",
        "2026-12-02",
        "67b8f876a5e89f978dff5a7d251a02bb7398157bd714064dc1f4ab26f3ecda55",
        "007450497f8514b617cc793106fa522201bf2e1ae91fd3c7400f0d0caf9b3ec5",
        "17d8cc3417b4a25e9b38121deb03f2fc351aec745f39cc5ae4199fdccaee00db",
    ],
    "NJ": [
        "2026-12-03",
        "2026-12-07",
        "2086341234f073c38d6c807b9d89a6ad3b1a203916cd471ff71c6c7f89d31279",
        "8466882eb37c63188dd08f55dfcc03e4089176862c65f5de539f64afa2b089c9",
        "1de21d0247f255415ddb31d2b90f759c8e484b7107404a1e6d72fbe0f0a382d3",
    ],
    "PA": [
        "2026-12-02",
        "2026-12-02",
        "c6db2e363fd2aa7cf0d465354f74d1a2ac0f9cda31bf60aa67363631e3143c8c",
        "224869ceb9650aa804be9273dd9ffe3dbd2f63f44037c259a97e1d239057a9b0",
        "3cc97aa7ba303af83c2cbcc2704ec3209a144db21f98f21b071cfb81c3c34ebc",
    ],
    "NV": [
        "2026-12-03",
        "2026-12-03",
        "6c1753e66ca444ca5dce9c9cba9aa9299e63440a23fb49af8d36f052a1100ece",
        "d498e64b5577917f6927bf6840241e47840e663da04ab8332b3ab37ea659f8b4",
        "e23db06263f34055c59b09d945fec295e23e40078fe0e129307352ef0ab834ce",
    ],
    "MI": [
        "2026-12-02",
        "2026-12-02",
        "821c6df95fdea965bdeb8e9218d3416d913c71a7aee3232067383546b14b4c2b",
        "5788fd70f9225d5b1155f575dc592ac3a3761d2f5a17e4c6a1ec42140129b451",
        "a77a834fb15e85612222f0faaf61037b55c51ce07ab4bc246065eebe7c3cec34",
    ],
    "LA": [
        "2026-12-02",
        "2026-12-02",
        "84bae9f2d88d70d9f1f685fe192a9cb90195704a70e9528cdc838f2ecfcb0c25",
        "a39a72a4b37a895710919ada73a1a185449160efe195b8210fbac293e017b17b",
        "0acdf3f92e73467e39054f6350b1d884fcf1efa5c60b73783e012f18bcf88f44",
    ],
    "AR": [
        "2026-12-03",
        "2026-12-03",
        "486f026476da244103a2844c959db498219d02b1c1b149b2017a21e35ebe0f81",
        "70c4864a9753ce3c3f3b590970bf7d278ac6ede8f4d82c853cfae23871aba134",
        "36cebed9d7ca2afb54c592c04c52f8b84b0e165f48ec25b184f14518d89f207c",
    ],
    "FL": [
        "2026-12-02",
        "2026-12-02",
        "6572795d974c2e4fa4011347b6c3e70506ab54f04bc31b779cb6cf3a2c6d3afe",
        "19507406169c52a8deddb541e76343c0b90843d1e9d6879532e82e8a7ca8e856",
        "efca11bcb1d15d84642fdbaf34aeb2181bafc69fbc73fe5bf91c35d47cd51e0c",
    ],
    "OH": [
        "2026-12-02",
        "2026-12-02",
        "a9353b21af38017f1b5147f6192d3dca23f91804eee0dd754bd61226a34489d0",
        "d3da12aa652333d70cf8d1f54f0bc5ec3ac319ddfd3a8e3bf984fd2a57aa636e",
        "a94bf47c29f46f2b6416b099b0a56858561c206216e702cf4486a8ca1dbf40b7",
    ],
    "IN": [
        "2026-12-02",
        "2026-12-02",
        "410b8753b78721268f4bd6ece5f01e11e44c21c8c3ea7418e7af8d17dd79ce6a",
        "64bd55170f20cb8f2c31a536d2118ea4210f293048fefc53d8e4d9e3ceb629c3",
        "4b370bedb719fad56ee86fc145e394bda3c8db885a13dfa34ca1e5b57debb747",
    ],
    "NC": [
        "2026-12-02",
        "2026-12-02",
        "bfdb87eecbbaecaf64efc6b5352ce1bda69eb9266332ebb88daa3044229bc260",
        "6b51415018c7c08ab85916070d9ad71cfb4f74eae0d8d21319d952127b2e602c",
        "dde1029dd9fdfdae469f9e90a9abce4257f69f7edd69a2b7365036e1bbeb5967",
    ],
    "TN": [
        "2026-12-02",
        "2026-12-02",
        "6ed94c9e980384f0335c95504b0e4710a3dd1d9d9bd2f0e12b4c5b556feacdfc",
        "29c41804296abdb2c73ff3790bfe8e7e1c59d6eec0baefd245775dd2fd5bfa15",
        "81959e0f288a86dabfbbf876984b845fe5ad1999605323acf3097a5805d665da",
    ],
    "MO": [
        "2026-12-03",
        "2026-12-07",
        "db904e35b3b95521a4e84084cf87e5e472a2c7a51789d5eb2e8b4bdac6a18971",
        "7c1f07639ecce3643f18b69a6e80feb5549d15d9a7ebf3baa037be0b55f4e748",
        "916687bd41a262d4d17e6ecf71d670a247aed99bde1c659d6e8a3c148057c117",
    ],
    "MS": [
        "2026-12-03",
        "2026-12-03",
        "8d0c78cd55bec9cbcda28dc8169ab70566e48afa034fae53636bc21e97e351a0",
        "39d294ccad7a80e815598f4b4102ebe01ca660f9968f61051fb512e5e6fef951",
        "d7e170008d1f34cad386d16a8e10dffc56d36482656ecc5cc9de5ec67d980ec8",
    ],
    "SC": [
        "2026-12-02",
        "2026-12-02",
        "c57b36a5938f98172febf5b53934befc63bd1593199273d0898e2da879463bce",
        "e67295851de160c430c8f93317e1ecf9240f8ad03066aaf8dd860aef1c5df66d",
        "0fc6e5cda633c6587cd1db18f9342ab441ee6df0d787acda285eb28d98deb73a",
    ],
    "AL": [
        "2026-12-03",
        "2026-12-02",
        "bdf62c474bc2d9a9bc3df3bedd8cb1cfa473f8007b9b1012d43b33900624d318",
        "310d4e38f960bd36a6ec5524fb935b6dbf2829ca8ef8006dc30586d60f910c52",
        "d339ab1f17d65e1ceb80e8ff74eb5608fffb06c836bf04a300baafbcb5663eff",
    ],
    "IA": [
        "2026-12-03",
        "2026-12-03",
        "5917cf8675463016f3367805d4f28cdf6eec10af73ac5eb3297b38fd38a52219",
        "62675e64220c6f39532fe22b7a0e2f4db0a5a479ce67598c6144ae4ac4c9a30f",
        "59ddb4745b7638cdb4645f5446ec73cff5afce6f199e316ee8f6d5e02053d15f",
    ],
    "NE": [
        "2026-12-02",
        "2026-12-02",
        "3dc17a52fd44287a12796648f6811aeee9986d83f02f5207c3704fca411f9718",
        "3c351f74c0ec57878f7408e4734013f828957564298bec1e4d2c38a41d5c2884",
        "bbe6af48a598108a1a0ba47ff565c0e871f6a7c881054b47e3ad938749445da9",
    ],
    "AZ": [
        "2026-12-02",
        "2026-12-02",
        "e9da8166f47420ee680cdd6c1e5337e1ace4dd66de3e88be2d0ab380d1137f2a",
        "589b5c32ffeff2ece3f5e4dccd75d7bed65b3c059dc60ad57b45b805d48e4b1c",
        "dad6a52ae4d65ad74c6fe2429d32ebe3c4ddbda1b49ce9556ea0192ab8e60b40",
    ],
    "OK": [
        "2026-12-02",
        "2026-12-02",
        "7ac90051e49529ebcbf1998295ccc406da29934f4bc713f65c859d576caac3ba",
        "54dbcd590fc3a69d789d678d3932d50bcda31ca3044e9d9ff30a824305ef30b8",
        "92a7814b511ce2bb934e9641afea242293a82e163e8bb28bf7098e741ab824a6",
    ],
    "KS": [
        "2026-12-02",
        "2026-12-02",
        "97b7836dc43e25b04cc14d6d2e27c3f86928fbf77289d7cb6f26a8236c589fd8",
        "99f75bbe2116e7b5ba64669d51a0b3c2e7787c6b69fa6aa6d2e6a3688cac0c26",
        "4e561db3fc084d158f993156e4cf1209afe102668e41b2e882281c96abf2cda7",
    ],
    "TX": [
        "2026-12-02",
        "2026-12-07",
        "cd585e772e5f55983cd6acd67740f07b9e62002b1537ce27b8aea63c83d4c633",
        "359955a56e3cf07731ea56ba6d12ab5dc9b296897fb22bfa8e73e097e3978d34",
        "b735c6be31352e64ffe4cfc4f42b96e3150d1ac16ccc5076cfbb924e1b22b92c",
    ],
    "GA": [
        "2026-12-02",
        "2026-12-02",
        "bdd51118ed600e8c33ebfe3ad54c5cce1dc91faaa4af1d04ab918e35db906c67",
        "4aedfc853d94663e29c03826e08300b9eac63cdab8b0ce58a7aac116eac02191",
        "2d18f515eaf87a2c69fccb32ae27ac4beb413078f65c4ec03d60b93424384dc7",
    ],
}


def url(state):
    day = SOURCES[state][0]
    return (
        ORIGIN
        + day
        + "_centene-management-company-llc_ambetter-"
        + state.lower()
        + "_in-network.json"
    )


def group_names(raw):
    labels = {}
    with zstd.open(raw, "rb") as stream:
        for r in ijson.items(stream, "provider_references.item"):
            key = str(int(r["provider_group_id"]))
            names = r["network_name"]
            require(
                key not in labels
                and isinstance(names, list)
                and names
                and all(isinstance(n, str) and n.strip() for n in names),
                "Ambiguous group",
            )
            labels[key] = sorted(names)
    require(labels, "Missing provider references")
    return labels


def cache(state):
    _, date, sha, _, _ = SOURCES[state]
    reader = hashfile(READER)
    inputs = {"digest": sha, "reader": reader, "codes": codes(), "date": date}
    parent = ROOT / "normalized/national-coverage/ambetter" / reader
    out = parent / sha
    if out.is_dir():
        proof = json.loads((out / "evidence.json").read_bytes())
        require(
            proof["inputs"] == inputs
            and all(hashfile(out / f) == h for f, h in proof["hashes"].items()),
            "Cache drift",
        )
        return out
    raw = ROOT / "archive/blobs" / sha[:2] / (sha + ".json.zst")
    with zstd.open(raw, "rb") as stream:
        require(
            hashlib.file_digest(stream, "sha256").hexdigest() == sha, "Source drift"
        )
    labels = group_names(raw)
    with (
        reservation(420_000_000),
        tempfile.TemporaryDirectory(dir=data_directory(parent)) as tmp,
    ):
        source = Path(tmp) / "source"
        subprocess.run(
            [
                READER,
                "--input",
                raw,
                "--out-dir",
                source,
                "--outpatient-only",
                "--codes",
                ",".join(codes()),
            ],
            check=True,
            timeout=45,
        )
        meta = json.loads((source / "meta.json").read_bytes())
        require(
            meta["last_updated_on"] == date
            and meta["reporting_entity_name"] == ENTITY
            and meta["rate_rows"],
            "Header drift",
        )
        with duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "600MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d:
            actual = {
                str(x)
                for (x,) in d.execute(
                    "select distinct provider_group_id from read_parquet(?)",
                    [str(source / "providers.parquet")],
                ).fetchall()
            }
            refs = {
                str(x)
                for (x,) in d.execute(
                    "select distinct provider_group_id from read_parquet(?)",
                    [str(source / "rate_providers.parquet")],
                ).fetchall()
            }
            require(actual == set(labels) and refs <= actual, "Unresolved group")
        (source / "groups.json").write_text(json.dumps(labels, sort_keys=True))
        (source / "evidence.json").write_text(
            json.dumps(
                {
                    "inputs": inputs,
                    "hashes": {p.name: hashfile(p) for p in source.iterdir()},
                },
                indent=2,
            )
        )
        source.rename(out)
    return out


if __name__ == "__main__":
    for key in sys.argv[1:]:
        print(cache(key), flush=True)
