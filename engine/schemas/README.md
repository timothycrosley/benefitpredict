# Portable validation

Both schemas use JSON Schema draft 2020-12 with internal references only. Validate the JSON data before applying any transformations. Treat IDs, rating areas, ZIP and county codes as strings. Keep unknown amounts as JSON null. Omit optional flags instead of sending null. Use integer JSON tokens for cents, ages, counts and indices. JSON Schema treats 1.0 as mathematically integral, while the engine's integer decoder requires 1.

* [Engine envelopes](engine.schema.json) accept a request or response. Select `#/$defs/request` or `#/$defs/response` for directional validation. The operation chooses its input. `estimate` returns one quote, `rank_plans` returns an array and `simulate` returns one ranking per input household in order. An empty array is valid in both operations. The caller must correlate responses to requests in input order.
* [Policy manifests](policy.schema.json) describe explicit supported years. Validate referenced files with `#/$defs/guidelines`, `#/$defs/bands` for contributions, and `#/$defs/screening`. The checker verifies geographic coverage and federal interval continuity. Rust performs additional policy-specific validation. The [assistance specification](../spec/assistance.md) defines units, eligibility and sources.
* [Wire semantics](../spec/wire.md) cover arithmetic, ordering and cross-field checks. Raw benefit and source records may carry additional data. The schema validates common recognized fields, including the distinction between source dollars and normalized cents. The calculation engine resolves supported rules and returns incomplete results for unresolved terms. There is no inference that a schema-valid record is eligible, covered or priced.

Major schema changes require a new explicit schema version. Version 1 permits additive result fields and opaque source metadata. Do not silently reinterpret existing keys, units or null values. Versioning of policy data, engine builds and plan data is independent.

## Verification

From the repository root with Rust, Python 3.10+ and uv installed, run

```sh
CARGO_TARGET_DIR="$PWD/build/engine-target" cargo build --locked --manifest-path engine/Cargo.toml
uv run --no-project --with jsonschema==4.26.0 python engine/schemas/check.py \
  --runner build/engine-target/debug/bp-engine
```

The checker validates the schemas themselves, round trips JSON, checks all six operations through an actual JSON Lines runner and tests invalid messages. It distinguishes structural failures from semantic constraints such as matching state and FIPS prefix, unique plan IDs, member alignment, income and balance ranges, and arithmetic overflow. Runtime error codes are tested even when a schema cannot express the failure. The engine does not depend on a Python validator.

For local public catalog checks add `--real`. This uses Node and the [conformance market sampler](../conformance/catalogs.mjs) with the existing approved King County cache. No downloads or ingestion occur in the checker. This option validates one selected county per market and year with a synthetic visit, including incomplete results. It does not test every county.
