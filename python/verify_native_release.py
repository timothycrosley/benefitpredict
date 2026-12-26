"""Verify the released native artifacts consumed by a reader-only build."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen

# Matched to all native artifacts from the 0.2.0 release, Actions run 51676044889.
BASE = "38dd31fb671668850da3428f88954b95f0c2f999"
FILES = {
    "benefitpredict_native-0.2.0-cp310-abi3-macosx_10_12_x86_64.whl": "b1397f58936eb471ee54da07d1972bf6e3e551b32463c8be994410797f47ec3a",
    "benefitpredict_native-0.2.0.tar.gz": "268ed8fba5adad5e6822dbb74047a34cd43c79b904a3425d177cc5eff6161173",
    "benefitpredict_native-0.2.0-cp310-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.whl": "a23d78994ce4ff4b150a5700ee721cbbaf50a132f2f967728e5429826e65688b",
    "benefitpredict_native-0.2.0-cp310-abi3-manylinux2014_aarch64.manylinux_2_17_aarch64.whl": "f3574930acc5112cd806a6a3bed9e5e2a7f4789dc378e344a83f436b94b46cc2",
    "benefitpredict_native-0.2.0-cp310-abi3-win_amd64.whl": "b7b15662e399dda30cc7b46d3512ad7362b43b17e368f8e8f3a41db5a1edadc0"
}


def verify(out):
    subprocess.run(
        ["git", "diff", "--exit-code", "--quiet", BASE, "HEAD", "--", "engine", ":!engine/data"],
        check=True,
    )
    with urlopen("https://pypi.org/pypi/benefitpredict-native/0.2.0/json", timeout=45) as response:
        entries = json.load(response)["urls"]
    if {item["filename"] for item in entries} != FILES.keys() or len(entries) != len(FILES):
        raise ValueError("Unexpected native file set")
    out.mkdir(parents=True, exist_ok=False)
    for entry in entries:
        name = entry["filename"]
        if (entry["yanked"] or entry["digests"]["sha256"] != FILES[name]
                or not entry["url"].startswith("https://files.pythonhosted.org/")):
            raise ValueError(name)
        with urlopen(entry["url"], timeout=60) as response:
            body = response.read(2_000_000)
        if hashlib.sha256(body).hexdigest() != FILES[name]:
            raise ValueError(name)
        (out / name).write_bytes(body)
        print("Verified", name)


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
