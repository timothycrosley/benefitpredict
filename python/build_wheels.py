"""Build offline wheels from the checked launch snapshot. Run from the checkout."""
import argparse
from functools import partial
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
from check_pages import SITE, check
from benefitpredict_rates import STATES

US = SITE / "us"
PRICES = US / "prices"
BUILD = ROOT / "build" / "python-rates"
VERSION = "0.1.0"
SPLIT_VERSION = VERSION + "+split"
# Washington has its own site without the national county index.
WA = """adams asotin benton chelan clallam clark columbia cowlitz douglas ferry
franklin garfield grant grays-harbor island jefferson king kitsap kittitas klickitat
lewis lincoln mason okanogan pacific pend-oreille pierce san-juan skagit skamania
snohomish spokane stevens thurston wahkiakum walla-walla whatcom whitman yakima""".split()


def write_json(path, data):
    path.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")


def washington(package):
    counties = {}
    for i, slug in enumerate(WA):
        fips = f"53{2*i+1:03}"
        counties[fips] = slug.replace("-", " ").title() + " County"
        directory = SITE / "wa" / slug / "data"
        target = package / fips
        target.mkdir()
        services = json.loads((directory / "services.json").read_bytes())["services"]
        meta = json.loads((directory / "meta.json").read_bytes())
        write_json(target / "services.json", dict(services=services, carriers=meta["carriers"],
                                                  built=meta["built"]))
        for file in ("clinics.json", "clinic-prices.json"):
            shutil.copyfile(directory / file, target / file)
    write_json(package / "counties.json", counties)


def national(package, state, index, files):
    rows = json.loads((US / f"data/{state}.json").read_bytes())
    write_json(package / "counties.json", {k: v[0] for k, v in rows.items()})
    write_json(package / "codes.json", index["codes"])
    for fips in rows:
        for path in files.get(fips, []):
            target = package / path.relative_to(PRICES)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)


def build(name, populate, extras="", *, split=False):
    output = BUILD / ("wheels" if split else "nationwide")
    with tempfile.TemporaryDirectory(dir=BUILD) as folder:
        root = Path(folder)
        package = root / "src" / name.replace("-", "_")
        package.mkdir(parents=True)
        (package / "__init__.py").touch()
        populate(package)
        shutil.copyfile(ROOT / "LICENSE", root / "LICENSE")
        (root / "pyproject.toml").write_text(f"""[project]
name = "{name}"
version = "{SPLIT_VERSION if split else VERSION}"
description = "Offline BenefitPredict county and billing group rates"
requires-python = ">=3.10"
license-files = ["LICENSE"]

[build-system]
requires = ["uv_build>=0.13.7,<0.14"]
build-backend = "uv_build"
{extras}""")
        subprocess.run(["uv", "build", "--offline", "--no-cache", "--wheel",
                        "--out-dir", str(output)], cwd=root, check=True)


def reader(package):
    for name in ("__init__.py", "py.typed"):
        shutil.copyfile(HERE / "benefitpredict_rates" / name, package / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", action="store_true", help="Build separate state wheels")
    parser.add_argument("states", nargs="*", type=str.upper, help="Postal codes (default all)")
    args = parser.parse_args()
    if set(args.states) - set(STATES):
        parser.error("Use two-letter US state codes or DC")
    check(SITE)
    if sorted(json.loads((US / "data/states.json").read_bytes())) != list(STATES):
        raise ValueError("State list differs from published snapshot")
    BUILD.mkdir(parents=True, exist_ok=True)
    index = json.loads((PRICES / "index.json").read_bytes())
    files = {}
    for folder in ("", "kaiser", "moda", "networks"):
        for path in sorted((PRICES / folder).glob("[0-9]????.json")):
            files.setdefault(path.stem, []).append(path)
        for path in sorted((PRICES / folder / "groups").rglob("[0-9]????.json")):
            files.setdefault(path.stem, []).append(path)

    def populate(state, target):
        if state == "WA":
            washington(target)
        else:
            national(target, state, index, files)

    def bundled(package):
        reader(package)
        for state in STATES:
            target = package / "data" / state
            target.mkdir(parents=True)
            populate(state, target)

    if not args.split and not args.states:
        build("benefitpredict-rates", bundled)
        return

    deps = {s.lower(): f"benefitpredict-rates-{s.lower()}=={SPLIT_VERSION}" for s in STATES}
    for state in sorted(set(args.states or STATES)):
        build(f"benefitpredict-rates-{state.lower()}", partial(populate, state), split=True)
    extras = "\n[project.optional-dependencies]\n"
    for key, dep in deps.items():
        extras += f'{key} = ["{dep}"]\n'
    extras += f"all = {json.dumps(list(deps.values()))}\n"
    build("benefitpredict-rates", reader, extras, split=True)


if __name__ == "__main__":
    main()
