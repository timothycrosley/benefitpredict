# BenefitPredict launch changes

## Home and navigation

- Replaced the automatic King County redirect with a searchable alphabetical list of all 50 states and DC. Each entry describes what can be compared there. The links work without JavaScript.
- Added name and postal abbreviation search, result counts, an empty search message, mobile layouts and dark mode. The directory uses a list instead of a map.
- Routed Washington to its county picker and separate calculator. Other entries open the national calculator with the state selected. Added routes home from both calculators and the Washington directory.
- Preserved existing King County estimate links and the about, quality and contribution anchors.
- Added a generator that checks the directory against the [market coverage report](us-coverage.md). The national refresh now rebuilds both. Updated the README, national documentation and progress notes.

## What estimates mean

- Replaced plan endorsements with calculated cost labels. Revised close comparisons, alternative scenarios, clinic comparisons, January estimates and enrollment wording.
- Added tappable, keyboard-accessible ⓘ explanations to Washington results, county quotes, national comparisons and standard plan and benchmark comparisons. Cost ranking does not assess network fit, plan quality or drug coverage. Selected services and drug prices can still affect totals.
- Rephrased income, pregnancy, after-pregnancy, Apple Health, Medicaid and CHIP screening as estimates. Kept eligibility information separate from plan recommendations.
- Removed the Washington Save Money tab, preventive topic guide, advice links, related handlers and styles from all 39 county pages. Old selections fall back to the calculator. Vaccine searches point to plan benefits.
- Replaced national savings advice with Plan documents. Removed general preventive guidance, lifestyle and screening advice. Retained filed preventive costs, coverage exceptions, source links, pricing assumptions and specific plan benefits.
- Reworded preapproval, billing, appeals, community care and rewards material. Kept official processes, plan documents and factual sample appeal wording.
- Checked visible text and source excerpts for advice phrases. Where a filing gives advice, the viewer points to the source. Original source records, provider names and disclaimers remain intact.

## Coverage limits

- Replaced generic availability labels with descriptions of plan years, premiums, drug list counts and network matches where known. A match in a state does not establish participation for every plan or county.
- Added explicit network data messages for missing doctor, clinic and pharmacy matches, including searches, filters, saved selections, maps, failed directory loads and plan details. Removed negative markers that implied exclusion. Kept local listings distinguishable from verified participation.
- Clarified missing drug lists, complaints, ratings and travel information separately from network gaps.
- Distinguished missing quotes from incomplete care estimates. Excluded incomplete totals from rankings and labeled county examples and rate assumptions alongside estimates.
- Colorado shows 148 plans with county estimates or personal quotes. DC distinguishes CareFirst premiums from proposed Kaiser estimates and user quotes.
- Idaho, Oregon and Rhode Island identify estimated premiums based on state rate examples. New York flags provisional county availability. Vermont identifies the exclusion of catastrophic plans.
- Connecticut, Illinois, Kentucky, Maine, Massachusetts, Minnesota, New Mexico and Virginia separate 2027 county estimates from 2026 plan comparisons. This release adds no new verified individual rates or network records.

## Release checks

- Regenerated the Washington pages and synchronized versioned module imports to prevent duplicate downloads.
- Added directory, coverage summary, wording and ranking regression checks. Updated navigation, complaint and rating tests.
- Updated browser checks for mobile and desktop layouts, accessibility, search and navigation, ranking disclosures, network gaps, filed benefits and the remaining bill and community care tools.
