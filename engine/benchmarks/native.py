"""Compare in-process Blood and Rust pricing. Run on Linux with an idle CPU."""
import argparse
import json
import os
from pathlib import Path
import shutil
from statistics import median, quantiles
import subprocess
from tempfile import TemporaryDirectory

ENGINE = Path(__file__).resolve().parents[1]
BUILD = ENGINE.parent / "build"
CASES = ("copay", "coinsurance", "mixed", "family", "varied", "year")


def compile_pair(work):
    for file in ("package.blood", "pricing.blood"):
        shutil.copyfile(ENGINE / "blood" / file, work / file)
    shutil.copyfile(ENGINE / "benchmarks/native.blood", work / "main.blood")
    subprocess.run(
        ["blood", "build", "--release", "--opt", "3", "--lto", "full", "-o", "blood-runner"],
        cwd=work, env=dict(os.environ, BLOOD_CPU="native"), check=True,
    )
    flags = ["rustc", "--edition=2021", "-Copt-level=3", "-Ctarget-cpu=native", "-Ccodegen-units=1"]
    subprocess.run(
        [*flags, "--crate-name=benefitpredict_core", "--crate-type=rlib", ENGINE / "core/src/lib.rs"],
        cwd=work, check=True,
    )
    subprocess.run(
        [*flags, "-Clto=fat", "--extern", "benefitpredict_core=libbenefitpredict_core.rlib",
         ENGINE / "benchmarks/native.rs", "-o", "rust-runner"],
        cwd=work, check=True,
    )


def sample(work, language, cpu, reference):
    text = subprocess.check_output(
        ["taskset", "-c", str(cpu), work / f"{language}-runner"], text=True, timeout=30,
    )
    results = {}
    for line in text.splitlines():
        name, count, ns, total = line.split()
        if reference.setdefault(name, (count, total)) != (count, total):
            raise ValueError(f"{language} count or checksum mismatch: {line}")
        if name in results or int(ns) <= 0:
            raise ValueError(line)
        results[name] = int(ns) / int(count)
    if tuple(results) != CASES:
        raise ValueError(f"Unexpected workload list: {text}")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--pairs", type=int, default=30)
    args = parser.parse_args()
    if args.pairs < 6 or args.pairs % 2:
        parser.error("Use an even number of pairs (at least 6)")
    BUILD.mkdir(exist_ok=True)
    reference = {}
    pairs = []
    with TemporaryDirectory(dir=BUILD) as folder:
        work = Path(folder)
        compile_pair(work)
        for i in range(args.pairs + 4):
            order = ("blood", "rust") if i % 2 == 0 else ("rust", "blood")
            pair = {lang: sample(work, lang, args.cpu, reference) for lang in order}
            if i >= 4:
                pairs.append(pair)

    versions = {cmd: subprocess.check_output([cmd, "--version"], text=True).splitlines()[0]
                for cmd in ("blood", "rustc", "clang")}
    report = dict(cpu=args.cpu, versions=versions, counts_and_checksums=reference, ns_per_op=pairs)
    (BUILD / "native-timings.json").write_text(json.dumps(report, indent=2) + "\n")
    print(versions)
    print("Median ns/op [Q1, Q3]                     Rust/Blood   Blood wins")
    for case in CASES:
        b, r = ([pair[lang][case] for pair in pairs] for lang in ("blood", "rust"))
        def stats(values):
            lo, _, hi = quantiles(values, method="inclusive")
            return f"{median(values):5.2f} [{lo:5.2f}, {hi:5.2f}]"
        wins = sum(x < y for x, y in zip(b, r))
        print(f"{case:12} Blood {stats(b)} Rust {stats(r)}  {median(r)/median(b):.3f}x   {wins}/{len(pairs)}")


if __name__ == "__main__":
    main()
