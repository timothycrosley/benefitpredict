# Experimental Blood pricing engine

Stream county plans and practice prices directly into Blood with Node 22+.

```sh
npm install https://benefitpredict.org/guides/benefitpredict-data.tgz
npx --no-install bp-county DC 11001 2026 99213 | blood run -- prices
```

Use `stdin_market()` to read the stream or run `blood run -- lookup` for
a saved `market.json` in this directory. Use `read_market` on a trusted local file and `linked` within the same
snapshot. Check the plan and price evidence before interpreting results.

With Blood 0.0.22 and Clang 16+ installed, run `blood test` and `blood run`
in this directory. The package has no external dependencies. Use integer
US cents and resolved in-network terms for one member. Premium bands
support household ages. See [the guide](../../site/blood/index.html).

From the repository root run `engine/blood/check.sh` for the native tests,
example and differential suite. This requires Cargo and Python 3 as well.
The runner in `engine/core/tests/runner.blood` replaces the sample main
only in an isolated build directory. The Rust test generates 2,048
deterministic scenarios, pipes them into the compiled Blood executable and
compares structured results with the current Rust core. A mismatch prints
the index and synthetic inputs. No production files or household data are read.

After editing Blood sources run `python3 engine/blood/bundle.py` to refresh
the download. CI verifies the archive against the same source files.

The scope covers cost_share, PlanYear.apply (apply in Blood), estimate,
premium_for and annual_total. Direct network downloads, eligibility screening, assistance,
family ledgers and the full ranking contract remain outside this experiment.
