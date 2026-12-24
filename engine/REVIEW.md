# Rust pricing branch review

December 24, 2026 · Local review against main at 54a8e8be55a

## Release decision

Keep the new calculation paths opt-in. The production website stays on its
existing calculator. The reader remains independently installable. Run both
GitHub workflows on the reviewed revision before merging and follow the
[paired release checklist](../python/README.md#rehearse-a-paired-release)
before tagging. The historical [engineering report](REPORT.md) describes
the implementation, coverage and earlier measurements.

## Findings resolved

| Finding | Change and evidence |
| --- | --- |
| The Python tag would publish a reader with an unavailable native extra | Build native source and five stable ABI wheels, install the extra from local artifacts, check the platform set and publish native first. Pull requests and manual runs cannot enter either upload job. The native package now includes usage notes and the MIT license. |
| A zero-day Rust copay or empty age band input could return zero | Invalid inputs fail before mutation. An oversized household premium produces an overflow error. Conflicting inline price codes fail validation. |
| A malformed CLI line could drop subsequent requests and a large batch could expand into millions of results | Reject malformed UTF-8 per line. Bound the number of quotes and expanded claim lines together at 100,000 per request. Reduce batch size or estimate a single plan for larger workloads. |
| Quotes repeated a sensitive eligibility flag and could expose its value through a reason code | Removed both from quote payloads. Outcomes, inputs and result files still warrant private handling. |
| The WA Parquet release lacks alternate Silver designs and named visit midpoints | Added a separate, checksum-verified Python WashingtonCatalog. Every resolved offering matched JS for 39 counties across two years. A King County scenario produced nine complete reduced Silver quotes. No automatic cross-release joins. |
| National MCP compared annual income directly with monthly thresholds | Convert at the guide boundary only. An ended pregnancy no longer adds a baby to the current screen. Supplied deductible progress counts toward prior WA payments in the comparison. National drug scenarios with ambiguous prior balances return an explicit error. |
| The packed JavaScript client inherited private metadata and accepted any engine version | Keep the checkout private, remove the flag only while staging, require the paired WASM version and test the installed tarball. |

## Release scope and simulation follow-up

The engine matrix runs on pull requests touching the engine, Python SDK
or its own workflow. Manual runs remain available for changes to reference
calculators or integration fixtures. The mobile and Blood experiments were
deferred from the release tree.

Simulation now groups by county and ZIP within bounded input windows and
reuses eight recently loaded markets per iteration. The [mixed-market
measurement](benchmarks/README.md#interleaved-python-markets) checked full
result equality across 3,506 estimates. Export tests cover typed empty files,
exclusive creation where hard links fail, competing writers and interrupted
copies. Readers should wait for export completion on filesystems without
atomic hard links.

## Verification

* 29 Rust tests, including 5,151,505 bounded events and 98,304 ordered sequences. Formatting, Clippy, policy and schema checks passed.
* Each of Rust CLI, installed Python native and Node WASM passed 101,257 reference cases and 2,876 sampled market outcomes. The latter include 949 unresolved care cases. See the [coverage table](MARKETS.md) and [reviewed differences](conformance/DISCREPANCIES.md).
* 2,401 WA offerings agreed across the independent Python and JS catalog adapters. On Linux x86-64 CPython 3.12 the reader passed 16 tests with five expected skips. The matching extra enabled all 21. Both source archives installed together and passed all 21. Strict Twine checks passed for all four distributions.
* Eight isolated npm client tests, TypeScript compilation, Chromium with network blocked, the opt-in site preview and all four required repository browser suites passed.
* 555 Node tests including the four experimental MCP tests. Default pytest passed 505 with nine expected skips. The local native and synthetic fixture configuration passed 514 with no skips. Pages budget, restricted wording scanner, care pins and AI guides passed.
* Both workflows passed actionlint. Local workflow checks covered five manual and tag cases plus complete and incomplete synthetic wheel sets. Hosted checks remain outstanding.

## Remaining release gates

1. Verify hosted Linux, Windows and macOS artifacts. The Linux development wheel alone does not establish portable compatibility.
2. Confirm ownership, environment approval rules and PyPI Trusted Publishing for both projects. Public registry reads returned 0.1.0 for benefitpredict and no published native project or npm package. These checks cannot establish name availability or pending publisher configuration. The npm release candidate is a separate decision. No npm upload workflow is enabled.
3. Review [policy and source assumptions](spec/assistance.md) before external release. No income assistance for 2026 or for 2027 CO, DC, NY and OR. Alternate schedules, provider joins and some compound cost shares remain incomplete. Keep unresolved estimates visible. A bare billing code, drug label or unverified price cannot determine patient cost. Do not replace the full website or enable routine online MCP comparisons on these results alone.
