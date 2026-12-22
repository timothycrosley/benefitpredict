# Nationwide calculator release review

December 22, 2026 · `nationwide-shared-ui` · Original review base `2b5c81a3d`

The calculator runs in all 50 states and DC. All 3,143 county and county-equivalent
routes resolve to the same application entry. King and Harris use one layout
for shopping, the selected plan, cost estimates, provider search and the
secondary tools described below. The [rendered comparison](nationwide-rendered-parity.md) covers all 51
markets plus a second Washington county. **Current negotiated price coverage remains
partial.** The [51-market tracker](nationwide-shared-ui.md) separates what the
interface can do from the evidence available in each market.

The owner approved merging and deploying the website after local review.
The release candidate includes the estimate marker styling from `ce81c2147`
and the Washington search fix from `7e3af20c1`. No new ingestion, separate
data publication or schedule change is part of this release.

## Draft pull request

**Bring Washington’s plan comparisons, pricing bars and care tools to all 51 markets**

The first visit now includes an editable, priced example wherever the
calculator has usable benefit rules and price evidence. Featured and ordinary
plans use the same annual cost display, including a scale, Least, Estimated
and Most labels, and a breakdown of premium and care. The endpoint circles stay on the
price scale. When an estimate falls within nine pixels of an endpoint, its
vertical tick moves slightly for legibility. The dollar amounts are unchanged.
Missing premiums, unpriced care and unknown limits are shown explicitly.

The application shares household setup, navigation, example search and
survey options, service quantities, reward controls, comparisons and
secondary tools. It retains current and historical plan information,
Medicaid and CHIP handbooks, Medicare, local plan benefits, drug lists,
cash prices, directories, encrypted transfer and offline recovery.
This review uses the existing releases. No new ingestion or publication
is part of the change.

For review, start with [Harris before and after](../build/shared-ui/parity/harris-pair.png).
Compare King and Spokane against Harris with two visits, change a quantity,
sort by the maximum, and try a mixed household. In Denver add a monthly
premium quote. In Hartford compare the current standard designs and then
choose the historical plan list. Check the [market exceptions](nationwide-rendered-parity.md#how-to-interpret-the-gaps)
and [test record](#verification).

## What is shared

| Responsibility | Implementation and boundary |
| --- | --- |
| Application | [Entry](../site/app/entry.js) mounts [one workspace](../site/app/application.js). It owns the header, household editor, examples, keyboard navigation, mobile shortcuts and selected-plan controls. The directory, county and ZIP paths retain existing links and aliases. The 3,104 non-Washington stubs load a single catalog template. The 39 existing Washington pages keep their installation scopes and load the same versioned entry. |
| Calculations | [Common functions](../site/app/engine.js) handle premium bands, poverty guidelines, benchmark credits, deductibles, copays, coinsurance and annual totals. Source rules resolve rating tiers, plan variants, exceptions and family accumulators. The [featured plan](../site/app/plan-view.js) distinguishes premium-only and care-inclusive estimates. Missing costs stay out of comparable totals. |
| Source panels | The former standalone scripts [app.js](../site/wa/king/app.js) and [national.js](../site/us/national.js) now attach to that workspace. They adapt the available evidence, source-specific inputs and calculation rules to shared components. The [plan views](../site/app/plan-view.js) render sorting, priorities, expandable rows, price ranges, the estimate selector and claim lines. The [directory](../site/app/directory.js) renders the common search fields, map controls and result rows. Both share [responsive layout rules](../site/app/layout.css). Service books supply Apple Health, workplace, clinic, cash and detailed bill views. Catalogs supply plan benefits, drug lists, documents, state guides and historical records. New common behaviors belong in `site/app/`. Preserve Washington's [AI guide](../site/wa/llms.txt) and [MCP setup](../site/wa/ai/) with their existing scope. |
| Coverage and plan tools | [Programs](../site/app/programs.js) renders income screening, program choices and side-by-side comparisons. Apple Health and state Medicaid handbooks supply different evidence. [Tools](../site/app/tools.js) mounts the same prescription search, formulary results and document browser, with available years and insurer links supplied by each source. |
| Details and dialogs | [Plan details](../site/app/secondary.js) supplies the summary, benefits, guide actions and comparison table with difference and print controls. [Dialogs](../site/app/dialogs.js) manages one native dialog for comparisons, privacy, transfer and offline use. Closing it restores the live controls and clears sensitive transfer fields. Shortlist sharing, Washington renewal scenarios, Medicare and hospital cash prices remain available where supported. |
| Evidence | [Release loader](../site/app/releases.js) validates pinned catalog, index and price bytes, bounds decoded caches and rejects stale results. Lookup joins plan, year, service area, county, network and provider within one release. The shared procedure vocabulary supports code search. A price can be applied to a bill only by choice. |
| Privacy | [Consent](../site/app/privacy.js) saves locally by default. Opting out clears saved households and comparisons across counties and retains the opt-out flag. Federal eligibility answers stay out of storage and shared links. An explicit install uses an encrypted fragment and a separate, restricted key for at most ten minutes. The standalone app checks the county and absence of a saved household. Key deletion and encrypted file import remain available. |
| Offline | A saved county includes the calculator and selected catalog. A failed replacement retains the previous copy. Optional guides, maps, providers, price searches and updates may need connectivity. Saved plan files and household data have separate lifecycles. |

[Care controls](../site/app/care.js) supply a common service search,
categories, example cards, quantity controls, survey validation and reward
settings. The existing public 2023 survey supplies counts alone. The same
public file ships under the Washington release. Catalog markets retrieve it
when opening examples or saving an offline county. They use their own
available service prices. No personal information is included in that request.

[Benchmark selection](../site/app/benchmarks.js) loads the small public price
index and applicable aggregate files for the starting comparison. Provider
groups, detailed negotiated price shards and map searches remain on demand.
Benchmarks are labeled. A care-only scale stays separate from annual costs
until a premium is supplied. The current-year design and quote tools also
use the shared scale and preserve available endpoints.

A featured plan keeps its actions and appears once in the results. Filtering
or reordering the list updates which plan is featured. Both bill views subtract
a positive plan contribution with a leading minus sign (for example, `-$14.35`).
Zero stays unsigned.

The [state and county selectors](../site/app/location.js) use the public state
list and each source's area names. Washington reads its county directory and
keeps the original browse link if either list is unavailable. Changing state
only navigates to a public geography. ZIP and household inputs stay local.

The shared plan screen explains enrollment, links to the relevant marketplace
and lets someone dismiss the reminder. This does not submit enrollment or send
any household details. The reminder follows the lifetime of the selected plan.
A catalog selection lasts for the comparison. Washington's saved household
can retain the selection and acknowledgement on the device.

The same care search folds categories on phones and keeps typed matches
visible. When a quote is ready, its estimate appears directly below the search.
Manual quote fields stay accessible for plans with incomplete prices. ZIP and
distance controls use the same choices from 5 to 100 miles. Search results
still depend on the available coordinates and local provider listings.

Washington also gains protection against early edits
being overwritten during restore, improved QR recognition and clearer treatment
of incomplete estimates. Other markets keep their comparisons, saved plan files,
subsidy and eligibility guidance, provider search, pharmacies and supplementary
views. Each Medicaid guide loads independently so an unavailable document does
not block the rest of the calculator.

The branch also isolates the source-directory test output, restores the storage
helper needed by the Medicaid checker, validates Massachusetts first-tier benefit
columns and adds opt-in positive-price validation before replacing a local rate
file. No batch jobs were added or run.

## Pricing and program limits

The existing December 20 [bundle](https://data.benefitpredict.org/releases/marketplace-bundle-2026.12.20.57692a76aba0196f/index.json)
and [catalog](https://data.benefitpredict.org/releases/marketplace-2026.12.20.1/index.json)
were checked against local copies. The catalog audit covered 3,676 county-year
selections and sampled a real code, plan and provider join in each of the 50
markets outside Washington. It did not inspect every individual rate.

| Measure | Result and interpretation |
| --- | --- |
| 2027 catalog outside WA | 54,720 of 123,693 listed county-plan pairs have at least one price match (44.24%). The other 68,973 lack a match. New Hampshire has some evidence for every listed pair. 38 markets have partial evidence. |
| Plan IDs and weighting outside WA | 771 plans have an exact match somewhere and 2,579 have inferred matches only. The matched plans account for 124,977,818 of 195,905,440 projected filing member-months (63.79%). Exact-match plans account for 12.03% of that denominator. A match in one county credits the whole plan in this projection. It cannot measure actual enrollment, claims or local provider access. |
| Historical only | CT, DC, IL, KY, MA, MD, ME, MN, NM, VA and VT have only 2026 negotiated evidence. DC, MD and VT list 2027 pairs with zero matches. The other eight lack a usable 2027 county-plan denominator. Historical comparisons require an explicit choice. Where available, current premium references remain separate. |
| Washington | The separate service-book check covered 39 counties. Of 1,194 listed 2027 pairs, 1,078 have verified network links to price evidence, 84 use shared files with provider scope unverified and 32 lack a matching positive price. The network-link classifications differ from catalog plan-ID matches. |
| Public programs | Apple Health remains specific to Washington. Outside WA, [reviewed sources](medicaid.md) cover 253 plan entries in 41 markets and guidance only in nine. All 1,010 references including WA passed local structural validation. Dates and service areas vary. No live link recheck was performed. |

An exact ID does not prove network participation, benefit coverage or eligibility.
Inferred matches and historical years are labeled. If verified prices are missing,
the user can supply an insurer quote. A failed catalog check discloses the earlier
site catalog for the selected year. The app cannot infer a free service or a denial
from missing data. No browser access to private Hugging Face staging is needed.

## Visual review

The [final Harris desktop capture](../build/shared-ui/unify/deploy-gate/tx-1366.png)
and [King phone capture](../build/shared-ui/unify/deploy-gate/wa-390.png)
show the final 4 × 18 pixel estimate tick. The larger review archive below
predates the change from the round estimate marker.

Open the [interactive review](../build/shared-ui/parity/index.html) locally.
It contains 2,310 screenshots for 52 areas across 51 markets. King and Harris
are selected initially. Use the reference menu to compare Spokane or any
other area. First visit and Two visits support desktop, tablet and phone.
Before / after compares the same location with the starting commit
`3479aae28` at desktop and phone widths. The screen selector includes
year gates, care editors, the national survey, comparisons, estimates,
programs, formularies, guides and dialogs. Open any screenshot at full size.
The viewer check loaded all 2,310 captures at their expected widths.
A separate browser pass reconfirmed both sets of displayed amounts against
the running King, Spokane and Harris calculators.

- [King and Harris](../build/shared-ui/parity/initial.png) show the default
  care baskets. [Harris on a phone](../build/shared-ui/parity/harris-phone.png)
  shows how adding care affects the total. Its first 13 cards now have
  13 ranges, including the featured card. The earlier comparison had none.
- [Two visits](../build/shared-ui/parity/match.png) uses the same single
  adult and care quantities. The [51-market audit](nationwide-rendered-parity.md)
  separates full estimates, care-only ranges, premium endpoints and reference
  years. A modeled estimate can exist without a verified provider price.
- Manual review included the shopping screenshots for every market and
  focused comparisons of the controls, year-specific tools, mobile pricing
  bars, estimates, expanded plans, prescription results and dialogs. Browser
  checks covered marker overlap and positions, example quantities, sorting,
  filters, household and coverage changes, quotes, saved comparisons,
  rewards, spending and offline reloads.

### Earlier baseline captures

The following captures and timings predate the King and Harris alignment.

Local screenshots and logs live under the ignored `build/shared-ui/` directory.
These links work in the review checkout only. They are intentionally absent
from Git and Pages. Each pair shows the desktop and phone views, respectively.

| County | Baseline | Shared calculator |
| --- | --- | --- |
| King, WA | [Desktop](../build/shared-ui/before/wa-king-1366.png) · [Phone](../build/shared-ui/before/wa-king-390.png) | [Desktop](../build/shared-ui/verified/wa-king-1366.png) · [Phone](../build/shared-ui/verified/wa-king-390.png) |
| Spokane, WA | [Desktop](../build/shared-ui/before/wa-spokane-1366.png) · [Phone](../build/shared-ui/before/wa-spokane-390.png) | [Desktop](../build/shared-ui/verified/wa-spokane-1366.png) · [Phone](../build/shared-ui/verified/wa-spokane-390.png) |
| Harris, TX | [Desktop](../build/shared-ui/before/tx-harris-1366.png) · [Phone](../build/shared-ui/before/tx-harris-390.png) | [Desktop](../build/shared-ui/verified/tx-harris-1366.png) · [Phone](../build/shared-ui/verified/tx-harris-390.png) |
| Los Angeles, CA | [Desktop](../build/shared-ui/before/ca-los-angeles-1366.png) · [Phone](../build/shared-ui/before/ca-los-angeles-390.png) | [Desktop](../build/shared-ui/verified/ca-los-angeles-1366.png) · [Phone](../build/shared-ui/verified/ca-los-angeles-390.png) |
| Miami-Dade, FL | [Desktop](../build/shared-ui/before/fl-miami-dade-1366.png) · [Phone](../build/shared-ui/before/fl-miami-dade-390.png) | [Desktop](../build/shared-ui/verified/fl-miami-dade-1366.png) · [Phone](../build/shared-ui/verified/fl-miami-dade-390.png) |
| Cook, IL | [Desktop](../build/shared-ui/before/il-cook-1366.png) · [Phone](../build/shared-ui/before/il-cook-390.png) | [Desktop](../build/shared-ui/verified/il-cook-1366.png) · [Phone](../build/shared-ui/verified/il-cook-390.png) |

King and Spokane were byte-identical at 1366 × 900 and 390 × 844. Additional
checks covered long names on a [phone](../build/shared-ui/after/fl-miami-dade-390-leader.png),
[historical results in dark mode](../build/shared-ui/after/il-cook-768-leader-dark.png)
and map framing for [Alaska](../build/shared-ui/after/ak-aleutians-west-390-map.png),
[Hawaii](../build/shared-ui/after/hi-honolulu-390-map.png) and
[DC](../build/shared-ui/after/dc-district-of-columbia-768-map.png). The 12 final
route captures and 12 focused views recorded no horizontal overflow or page errors.

Local resource transfers rose from 2,676,553 to 2,697,539 bytes for King
(62 to 68 resources) and from 1,412,567 to 1,774,140 for Harris (41 to 61).
The other three catalog pilots added about 342–390 KB per initial view. Loading
only the selected guide limits that cost. King desktop load measured 114 ms before
and 22 ms after, phone 76 ms and 28 ms. These are single local navigation samples
with host and cache effects. They do not measure time to a usable estimate or
predict production speed. See [before](../build/shared-ui/before/metrics.jsonl)
and [after](../build/shared-ui/verified/metrics.jsonl).

## Verification

All required checks passed locally. Results are in
[`build/shared-ui/unify/deploy-gate/`](../build/shared-ui/unify/deploy-gate/). The browser server
used the existing hydrated data with `python3 scripts/wa_site_r2.py serve --port 8123`.

| Command | Result |
| --- | --- |
| `python3 scripts/check_pages.py` | Frozen snapshot intact. 981,247,142 bytes within the 1,068,000,000-byte project budget. |
| `.venv/bin/python -B scripts/build_procedure_vocab.py --validate --require-scanner` | 284 concepts passed the full wording check. |
| `node --test tests/*.test.mjs` | 466 passed, zero skipped. |
| `uv run --with pytest pytest -q` | 435 passed, zero skipped. This workstation includes pre-existing local pipeline tests. `BP_STANDARD_READER` pointed to the existing binary for two optional fixture checks. A clean checkout has fewer tests. |
| `node tests/browser.cjs` | Passed. Washington desktop, phone, accessibility and recovery. |
| `node tests/national-browser.cjs` | Passed. Comparison, historical paths, aliases, mixed coverage, location changes, guide loading and accessibility. |
| `node tests/state-workflows.cjs` | Passed. All 51 markets, rendered price ranges and scale, keyboard controls, primary modes, income screening controls, prescriptions and plan documents at 360, 768 and 1360 pixels. |
| `node tests/offline-browser.cjs` | Passed. Offline files, saved plans, reimport and calculation parity. |
| `node tests/shared-browser.cjs` | Passed without a pricing mirror, including the two-visit scenario, survey, reward, mixed-family and quote checks. The [browser workflow](../.github/workflows/browser.yml) now runs this suite in CI. |

Additional local checks passed.

- [Shared browser tests](../build/shared-ui/prices/shared.log) used the approved
  local release mirror via `BP_RELEASE_MIRROR` and `node tests/shared-browser.cjs`.
  They covered mixed households, state changes, request privacy, opt-out,
  installation across profiles, county restrictions, offline recovery, blocked
  guides, malformed responses, exact and inferred historical matches.
- [Nine supplementary suites](../build/shared-ui/unify/deploy-gate-extra/status) exercised
  empty households, QR scanning, handoff, prices, offline use, installation,
  cash, updates and Medicare on a separate loopback server with local data.
- [Catalog audit](../build/shared-ui/pilot/release-audit.log) and
  [WA audit](../build/shared-ui/after/washington.log) used existing local files.
  The verified data volume had more than the required 400 GB free. No bulk
  data move was needed.
- The [route test](../tests/test_shared_evidence.py) checks the entry hash for
  Washington and the shared catalog template, FIPS coverage and a 2 KiB ceiling
  for county stubs. A local source-directory build under the ignored report
  path projected 981,446,216 bytes after substituting the two generated files.
  CI rebuilds from tracked sources only. The project budget cannot guarantee
  acceptance by the hosting provider.

The review used Chromium and local copies of published objects. Automated
accessibility checks and visual inspection do not certify WCAG conformance.
Physical iOS installation, browser sync behavior, live CDN headers and third-party
directory availability remain unverified. The branch contains no new pricing
tables, private staging credentials, map tiles, schedule or deployment changes.

## Release and rollback

1. Leave `main` and the website unchanged during local review. Inspect
   `git diff main...nationwide-shared-ui` and the market matrix. Obtain explicit
   owner approval before pushing the branch or opening a draft PR.
2. Before an approved push or deployment, repeat the full repository checks.
   Check a separate preview against the pinned public releases. Verify CORS,
   compressed-byte digests, MIME types, offline refresh and physical Home Screen
   installation. Confirm a sample exact, inferred, historical and unavailable
   result. Check final Pages size after rebuilding the sources directory.
3. Obtain explicit approval for both merge and production deployment before
   changing `main`. A push to `main` triggers the existing
   [Pages workflow](../.github/workflows/deploy-pages.yml). Monitor its
   checks and repeat the location, coverage, privacy and offline smoke tests.
   Keep data releases immutable and refreshes paused.
4. If a regression affects prices, household privacy, routing or startup, stop
   rollout. With owner approval, redeploy the last known good Pages artifact or
   revert the UI merge through review and run the same workflow. Retain its
   matching release pointers and the previous immutable objects. Confirm the
   old version loads, opt-out remains in force and deep links resolve. A saved
   offline copy can outlive a web rollback. Refresh or remove that county copy
   through its controls without clearing unrelated private data.
