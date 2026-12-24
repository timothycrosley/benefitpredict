# Reviewed differences and counterexamples

The default and real suites found zero unexplained mismatches in their final compared fields. The following observations matter outside those fields. They are not counted as successful comparisons of unimplemented rules.

| Case | Observation | Treatment |
| --- | --- | --- |
| California, one adult, $20,000 annual income | Legacy MCP uses annual income in a monthly screening comparison. The classification changes from above to within at $1,666.67 per month | Rust screens in consistent units. No change to credit. Keep the [minimal case](../contract/tests/assistance.rs) and review the original separately |
| WA King, 2027, age 34, plan 62650WA0020017, inpatient $30,000 and 10 days | First Rust pass applied all ten daily copays up to $11,800. The filed three-day cap yields $7,500, a $4,300 difference | Fixed and covered by [ledger tests](../contract/tests/market.rs) and [public catalog tests](../js/tests/catalogs.mjs). Reject repeated days for an ordinary office visit |
| WA King, 2027, plan 49831WA1940001, virtual $200 | $15 share came from a similar benefit | Same amount, now labeled as inferred with provenance and an explanation |
| WA plan with a zero price explicitly scoped to DC | First pass treated an unrelated price as known | Reject contradictory source scope. A matching zero remains valid. Reject a sub-cent benefit such as 0.00000001 dollars |
| Catastrophic plans and age 30 or older | Some reference surfaces display offerings without confirming an exemption | Apply WA canBuy consistently to comparisons. Hardship exemptions are not modeled |
| Missing reduced Silver design | A base design can differ materially from actual member cost | Null annual cost, issue missing_reduction. 18 unresolved reduced schedules in the sampled policy comparison. No cross-release lookup |
| National prior credits | The site applies supplied scalar credits to the first event's buckets | The v1 contract uses explicit medical and pharmacy credits per member. Compare only equivalent assignments |
| Claim order | Washington UI spaces basket quantities through the year | V1 is a billing sequence. Expand and interleave events explicitly to represent the same order |
| MCP urgent visit | Adding published service midpoints made an existing missing-price test unexpectedly return an annual amount | Check the published evidence and separately remove it from the test fixture, preserving both known-zero and missing-price assertions |
| Plan ranking ties | Some JS surfaces use locale-dependent ID collation | Use deterministic byte ordering after annual total and premium ties. Do not depend on the machine locale |

Preserve the inputs, source revision, engine and policy versions when adding a public counterexample. Use synthetic reproductions when a real household triggered a discrepancy. Keep personal details out of logs and fixtures. The runner prints the first two failures per mismatched field, so run it only with synthetic and approved public test inputs.
