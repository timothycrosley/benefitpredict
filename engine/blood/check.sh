#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
mkdir -p build
python3 engine/blood/bundle.py --check
work=$(mktemp -d "$PWD/build/blood-check.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$PWD/build/engine-target}"
cp engine/blood/*.blood "$work/"
(
    cd "$work"
    blood check
    blood lint
    blood test
    blood run
    cat >market.json <<'DATA'
{"version":1,"state":"DC","county":"11001","year":2026,"code":"00123","revision":"test",
 "plans":[{"id":"a","name":"Other","carrier":"Example","network":null,"evidence":null,"premiums_cents":null},
          {"id":"b","name":"Plan","carrier":"Example","network":"n","evidence":"exact","premiums_cents":[12000,null]}],
 "prices":[{"network":"n","provider_id":1,"provider":"Office","city":"Town","basis":"negotiated","role":"primary",
            "modifier":"","snapshot":null,"scope":null,"evidence":null,"cents":[1234,4567]}]}
DATA
    blood run -- lookup > output
    blood run -- prices < market.json > streamed
    cmp output streamed
    grep -Fx '2 plans, 1 rates' output
    grep -Fx 'Plan | Office | 1234 cents' output
    grep -Fx 'Plan | Office | 4567 cents' output
)
cp engine/core/tests/runner.blood "$work/main.blood"
(cd "$work" && blood build -o runner)
BP_BLOOD_RUNNER="$work/runner" cargo test --locked --manifest-path engine/Cargo.toml \
    -p benefitpredict-core --test blood -- --ignored
