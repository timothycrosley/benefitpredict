# BenefitPredict native pricing engine

This optional Rust extension runs local, experimental plan comparisons for
[BenefitPredict for Python](https://pypi.org/project/benefitpredict/).
Install the matched pair with `pip install 'benefitpredict[native]'`.
Use the reader's `estimate`, `rank_plans` and `simulate` methods.
The extension itself contains no market data and performs no downloads.

Estimates depend on available plan terms, network evidence and the caller's
inputs. Check incomplete results and assumptions before comparing plans.
The [calculation contract](https://github.com/timothycrosley/benefitpredict/tree/main/engine/spec)
describes method limits. Building from source requires a Rust toolchain.
