# CMS quality and Washington coverage examples

Run from the repository root using Python 3.14. Only the standard library is needed.

```sh
python scripts/marketplace.py
python scripts/marketplace.py --check
node --test tests/marketplace.test.mjs
uv run --with pytest pytest -q tests/test_marketplace.py
```

The first command downloads five CMS archives and atomically replaces
`site/wa/king/data/marketplace.json` after validation. The second checks the
committed snapshot against both years of the current catalog offline. For a
release review, pass `--output /tmp/marketplace.json` to build a candidate.
Use `--archives DIRECTORY` to replay local copies named `wa2026.zip`,
`qrs2026.zip`, `qrs2027.zip`, `survey2026.zip` and `survey2027.zip`.
Each source entry records its URL, SHA-256 and newest ZIP file date. The
checked date is the local Pacific refresh date. A file date can differ from
publication, survey and coverage years. Retain the prior snapshot on failure.
Review changes to the exception list, carrier evidence and counts before
accepting a new annual release.

## Quality reporting groups

[CMS Marketplace downloads](https://www.cms.gov/marketplace/about/health-insurance-quality-initiatives/downloads)
provide the nationwide QRS and QHP enrollee survey archives. The separate
plan-ID quality file has no Washington rows for plan year 2027. The script
matches the five-digit issuer, WA and product type. The same reporting
group can include multiple plans. The 2026 Washington exchange file supplies
product types for all 63 plans. There are 56 matching plans and 52 with a
published overall rating. Missing and suppressed values remain unavailable.

For 2027, the script records 23 plan-specific document checks. The links in
`plans.2027[planId].source` point to six Premera booklets and the first pages
of eight Ambetter, four Kaiser, two Regence and three CHPW benefit summaries.
Kaiser summaries marked HDHP alone do not establish an HMO type. We never
infer a current type from a previous year's plan ID. For 22 other plans a
single WA group exists for the issuer and is labeled issuer-only context.
Seven plans have no match. An ambiguous group or known type mismatch yields
no rating. Recheck the documented types against each year's plan-specific
source when renewing the catalog.

The QRS data dictionaries identify S1 as medical care, S2 as member
experience and S3 as plan administration. Plan years 2026 and 2027 respectively
use the 2025 and 2026 QHP enrollee surveys. The dashboard shows CMS case-mix
adjusted scores on a 0–100 scale. The sample size covers the reporting group
and can exceed a question's response count. Avoid interpreting a score as
a percentage or ranking small differences. No survey or rating changes prices.

## Comparing standardized examples with plan limits

The [Washington 2026 exchange files](https://www.cms.gov/marketplace/resources/data/state-based-public-use-files)
include three examples for each of 235 variants of the 63 local plans.
WAPlans provides reported deductible, copayment, coinsurance and excluded
expense amounts. WABenefits reports 25 annual combined outpatient
rehabilitation visits and 10 annual chiropractic visits for all 235 variants.
Discipline-specific rows can include day limits. The parser requires the
combined outpatient row and annual **visit** unit.

The audit checks 705 sets of cost components against the applicable medical
and drug deductibles and spending limits. It compares individual, embedded
or aggregate and family terms with the calculator's 2026 design tables,
including Silver 73/87/94 variants 04/05/06. For the two special variants,
02 uses zero limits and 03 follows the base schedule for these fields.
The UI only displays the selected base or Silver variant for 2026.

The JavaScript regression test passes each reported covered subtotal through
the engine using a synthetic full-share rule to isolate its cap behavior.
Four records exceed the published limit before adding excluded expenses. The two Premera Preferred Bronze childbirth examples
(01 and 03) exceed it by $50 each, Ambetter 61836WA0050007-01 by $30 for
childbirth and Premera 49831WA1940004-06 by $10 for fracture. These remain
as filed, with visible notices. New discrepancies or changed exceptions
stop the refresh.

These checks validate terms and published component arithmetic. The file
does not provide the bill-by-bill service sequence or a full variant copay
schedule. It cannot establish that every individual claim simulation matches
the official examples. The examples use independent, standardized cases
and do not replace the user's personalized basket.
