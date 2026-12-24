"""Stage a standalone crates.io distribution using the shared Rust sources."""

import os
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
OUT = ENGINE.parent / "build" / "rust-library"


def stage(destination: Path) -> None:
    for source, target in [
        ("rust/package.toml", "Cargo.toml"),
        ("rust/lib.rs", "lib.rs"),
        ("rust/market.rs", "market.rs"),
        ("rust/README.md", "README.md"),
        ("LICENSE", "LICENSE"),
        ("Cargo.lock", "Cargo.lock"),
        ("core/examples/compare.rs", "examples/compare.rs"),
        ("core/tests/pricing.rs", "tests/pricing.rs"),
        ("core/tests/bounds.rs", "tests/bounds.rs"),
        ("contract/tests/market.rs", "tests/market.rs"),
    ]:
        path = destination / target
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ENGINE / source, path)
    for pattern in ["core/src/**/*.rs", "contract/src/**/*.rs", "policies/*.json"]:
        for source in ENGINE.glob(pattern):
            path = destination / source.relative_to(ENGINE)
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, path)

    # Keep the CLI and standalone tests identical to their workspace versions.
    for name, alias in [
        ("contract/src/main.rs", "benefitpredict_contract"),
        ("tests/market.rs", "benefitpredict_contract"),
        ("tests/pricing.rs", "benefitpredict_core"),
        ("tests/bounds.rs", "benefitpredict_core"),
        ("examples/compare.rs", "benefitpredict_core"),
    ]:
        with (destination / name).open("a", encoding="utf-8") as stream:
            stream.write(f"\nuse benefitpredict as {alias};\n")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    project = Path(tempfile.mkdtemp(prefix="candidate-", dir=OUT))
    stage(project)
    env = dict(os.environ, CARGO_TARGET_DIR=str(OUT / "target"))

    def cargo(*args: str) -> None:
        subprocess.run(["cargo", *args], cwd=project, env=env, check=True)

    # Reconcile workspace root names while retaining pinned external dependencies.
    cargo("check", "--offline")
    cargo("package", "--locked", "--offline")

    # Exercise only the files Cargo unpacked from the actual release archive.
    version = tomllib.loads((project / "Cargo.toml").read_text())["package"]["version"]
    unpacked = OUT / "target" / "package" / f"benefitpredict-{version}"
    subprocess.run(
        ["cargo", "test", "--locked", "--offline", "--release"],
        cwd=unpacked, env=env, check=True,
    )
    subprocess.run(
        ["cargo", "build", "--locked", "--offline", "--release", "--bin", "bp-engine"],
        cwd=unpacked, env=env, check=True,
    )
    print(project)


if __name__ == "__main__":
    main()
