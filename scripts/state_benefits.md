# Washington 2027 benefit schedules

After [refreshing OIC rates](state_filings.md), run:

```sh
uv run --frozen python -m benefitpredict.regions.wa.state_benefits
uv run --frozen --with pytest python -m pytest tests/test_state_benefits.py
```

The generator joins county filings by 14-character HIOS ID. Cost shares
are for individual, in-network care. The same issuer may sell multiple
plans at one metal level, including different networks. A benefit design
does not establish which clinicians a plan covers.

## Evidence for the 29 products outside the King menu

- [Kaiser Northwest](https://healthy.kaiserpermanente.org/oregon-washington/support/forms/health-plans/individual-family-summary-benefits-coverage)
  lists eight SW Washington exchange SBCs for Clark and Cowlitz. The
  Bronze HSA 7800 and Bronze HSA 9500 designs differ before the deductible.
  Gold 0 includes the surgeon in its outpatient facility charge.
- [LifeWise](https://www.lifewise.com/summary-of-benefits/) lists ten base
  plans including separate Cascade and Cascade Select designs. The Essential
  Bronze deductible is $6,700 in 2027. Both specialist and urgent visits
  apply to it. Essential Gold has a $1,000 deductible.
- [Regence BlueCross BlueShield of Oregon](https://beonbrand.getbynder.com/asset/fa4f6f26-58f5-4e14-8088-bc3466417dc5/Consumer-Plan-Brochure-Regence-Individual-2027-CC.pdf)
  lists five exchange plans per network for Clark County. See pages 8 and
  10 for Individual Connect and Legacy. The Bronze Essential 9000 design
  shares its first four discounted visits across primary, specialist and
  urgent care. The brochure groups other covered care under a general
  coinsurance rate. Confirm specific services with Regence.
- [Ambetter Cascade Bronze](https://api.centene.com/SBC/2027/61836WA0050023-01.pdf)
  is distinct from the Cascade Select Bronze product offered in King.

## Scope and maintenance

The December 2026 review checked the identity and base limits for each
additional plan against its issuer material. The eight new nonstandard
schedules are transcribed in `state_benefits.py`. The remaining 21 use the
existing statewide Cascade designs. Keep this manual review separate from
the monthly rate import. Recheck source links and cost shares if the issuer
changes a plan or revises its documents. Do not reuse these tables for a
new benefit year.

The snapshot includes the 52 existing King products. Status `standard`
identifies an illustrative standard Cascade schedule from another plan.
Status `plan` identifies the issuer's own plan document, possibly a
multi-plan comparison guide. Each base plan's source can differ from the
document for a reduced-cost Silver variant. Status `unverified` leaves
the design empty and causes the published-snapshot check to fail.

For new nonstandard plans, a missing rule means the reference did not
establish that benefit. Do not infer a price or coverage from it. The
snapshot preserves existing modeled assumptions for the King products,
including the `assumed` field where applicable.
