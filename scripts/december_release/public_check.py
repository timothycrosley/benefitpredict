import hashlib
import json
import sys
from pathlib import Path


def main():
    states = json.loads(Path("build/national-release-map.json").read_bytes())["states"]
    import re

    log = Path("build/public-check20.log")
    checked = set(
        re.findall(
            r"([0-9a-f]{16}/../)\w+.json.gz 200 ",
            log.read_text() if log.is_file() else "",
        )
    )
    for state in sys.argv[1:] or [
        s
        for s, v in states.items()
        if v["prices"] and v["sha256"][:16] + "/" + s + "/" not in checked
    ]:
        info = states[state]
        key = info["prices"]
        folder = (
            Path("/mnt/benefitpredict/staging/national-prices-20261220")
            / info["sha256"][:16]
            / state
            / "web"
        )
        codes = json.loads((folder / "index.json").read_bytes())["codes"]
        for name in (
            "index.json",
            ("99213" if "99213" in codes else min(codes)) + ".json.gz",
        ):
            url = (
                "https://data.benefitpredict.org/" + key.rsplit("/", 1)[0] + "/" + name
            )
            import subprocess

            result = subprocess.check_output(
                [
                    "curl",
                    "--max-time",
                    "40",
                    "--fail",
                    "-sS",
                    "-H",
                    "Origin: https://benefitpredict.org",
                    "-w",
                    "%{http_code} %{header_json}",
                    url,
                ]
            )
            local = (folder / name).read_bytes()
            if not result.startswith(local + b"200 "):
                raise ValueError(url)
            headers = json.loads(result[len(local) + 4 :])
            if headers.get("access-control-allow-origin") != [
                "https://benefitpredict.org"
            ]:
                raise ValueError(url)
            print(url, 200, len(local), hashlib.sha256(local).hexdigest(), flush=True)


if __name__ == "__main__":
    main()
