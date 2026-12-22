# Rendered nationwide comparison

December 22, 2026 · `nationwide-shared-ui` · Local review

The [screenshot viewer](../build/shared-ui/parity/index.html) starts with King
and Harris. Choose Spokane as either side, switch to two visits or use Before /
after for the same area. Choose a screen to inspect individual controls. The
images and local logs live under ignored `build/shared-ui/` and stay off Pages
and out of the Git history. See the [release review](nationwide-shared-ui-release-summary.md)
for the verification record and the [source inventory](nationwide-shared-ui.md#market-matrix)
for year, network, county and plan-ID coverage.

## What a person sees

The first 50 comparisons outside Washington at `3479aae28` all opened with
premiums only and no range bars. All 51 sampled markets now display supported
endpoints. **42** have a full 2027 featured range. Another **four** have a
full featured range after choosing a 2026 reference. **One** requires a
premium quote to show an annual total. **Four** support only premium and
limit endpoints in the reference list. Those eight historical comparisons
require a deliberate choice. The current information comes first.

| Single adult, age 40, full year | First example | Least | Estimated | Most | Estimated with two primary care visits |
| --- | --- | ---: | ---: | ---: | ---: |
| King, WA | Mostly healthy | $5,624 | $5,754 | $17,424 | $5,626 |
| Spokane, WA | Mostly healthy | $5,370 | $5,495 | $17,170 | $5,372 |
| Harris, TX | Routine care | $5,388 | $5,501 | $17,388 | $5,488 |

These are rounded, illustrative values shown on the featured plan in each
view. The winning plan can change with the input. The Harris first estimate
combines $5,388 in premiums and $113 in care. Changing the care basket to
two visits reduces modeled care to $100. Before the change, Harris showed
$5,388 with no care estimate or range.

## 51-market feature matrix

Each row is a fresh local Chromium session in one county or equivalent area.
When the site asked for a ZIP, the first offered ZIP was selected. The first
comparison uses the default household with no income supplied, an empty
provider list and rewards off. The second clears care and selects exactly
two primary care visits. Spokane is a second Washington sample, excluded
from national counts. It also showed eight complete insured rows, ten drug
lists and four Apple Health choices.

- **Year** identifies the shopping list. “Ref” means an explicitly opened
  historical list. See the current-year tools below for what opened first.
- **First / two visits** counts complete *annual* bars among the initially
  rendered insured cards including any featured plan, before loading more.
  Full means all those cards support the calculation. Partial means that
  some do or care costs alone are priced. Blocked refers to the care
  projection. Known endpoints remain visible. The WA self-pay comparison
  has a genuine unbounded exposure and is counted separately.
- **Bill** describes the selected plan on opening its estimator. “Example”
  means a bill was already priced. “Select” means choose a supported service
  and rate or enter a quote. “Rules missing” means the reference plan has
  no usable visit table. A standalone benefit calculation also needs these
  rules. County offline controls remain independent of that calculation.
- **Rx** counts matched local drug files by plan in the formulary lookup.
  Its directory may include variants outside the filtered shopping results.
  Washington reports lists. “None” means no matching files. A file match
  cannot establish coverage for a medication or strength.
- **Options** records visible local reward and video choices. A dash means
  no applicable offer in the tested list. The HSA and prescription assumption
  panels were present across the sample.
- **Public programs** gives the reviewed statewide entry count and filtering
  basis. “Guide only” means no reviewed roster. Some rosters have a single
  local option, enrollment restrictions or part-county service. The
  [program audit](medicaid.md) covers the separate rules for those areas.

| Market | Area | Year | Annual pricing | First | Two visits | Bill | Rx | Options | Public programs |
| --- | --- | --- | --- | ---: | ---: | --- | --- | --- | --- |
| AK | Anchorage Municipality · 99501 | 2027 | Full | 12/12 | 12/12 | Example | 12/12 | Video | Guide only |
| AL | Jefferson County | 2027 | Full | 13/13 | 13/13 | Select | 60/60 | Reward + Video | Guide only |
| AR | Pulaski County | 2027 | Full | 13/13 | 13/13 | Example | 38/38 | Reward | 4 roster |
| AZ | Maricopa County | 2027 | Full | 13/13 | 13/13 | Select | 105/105 | Reward + Video | 6 county |
| CA | Los Angeles County · 90001 | 2027 | Full | 13/13 | 13/13 | Select | 31/41 | Reward | 23 county |
| CO | Denver County | 2027 | Partial · quote | 0/12 | 0/12 | Select | 86/90 | Video | 2 county |
| CT | Hartford County | 2026 Ref | Blocked | 0/13 | Blocked | Rules missing | None | — | Guide only |
| DC | District of Columbia | 2027 | Partial · mixed | 12/13 | 12/13 | Select | 24/24 | — | 3 roster |
| DE | New Castle County | 2027 | Full | 13/13 | 13/13 | Select | 29/29 | Video | 3 roster |
| FL | Miami-Dade County | 2027 | Full | 13/13 | 13/13 | Example | 162/162 | Reward + Video | 9 county |
| GA | Fulton County · 30004 | 2027 | Full | 13/13 | 13/13 | Example | 121/121 | Reward | 3 roster |
| HI | Honolulu County | 2027 | Full | 13/13 | 13/13 | Example | 16/16 | — | 5 county |
| IA | Polk County | 2027 | Full | 13/13 | 13/13 | Example | 43/43 | Reward + Video | 3 roster |
| ID | Ada County | 2027 | Full | 13/13 | 13/13 | Select | 59/79 | Video | Guide only |
| IL | Cook County | 2026 Ref | Full | 13/13 | 13/13 | Example | 71/78 | — | 6 county |
| IN | Marion County | 2027 | Full | 13/13 | 13/13 | Example | 55/55 | Reward + Video | 3 roster |
| KS | Sedgwick County | 2027 | Full | 13/13 | 13/13 | Example | 42/42 | Reward + Video | 3 roster |
| KY | Jefferson County | 2026 Ref | Full | 13/13 | 13/13 | Example | 42/42 | — | 5 roster |
| LA | Orleans Parish | 2027 | Full | 13/13 | 13/13 | Select | 49/49 | Reward + Video | 5 roster |
| MA | Middlesex County · 01431 | 2026 Ref | Blocked | 0/13 | Blocked | Rules missing | None | — | 19 town |
| MD | Montgomery County | 2027 | Full | 13/13 | 13/13 | Select | 43/43 | Reward | 8 county |
| ME | Cumberland County | 2026 Ref | Blocked | 0/13 | Blocked | Rules missing | 11/51 | — | Guide only |
| MI | Wayne County | 2027 | Full | 13/13 | 13/13 | Example | 82/82 | Reward + Video | 9 county |
| MN | Hennepin County | 2026 Ref | Partial | 5/13 | 5/13 | Select | 46/98 | — | 7 county |
| MO | Jackson County | 2027 | Full | 13/13 | 13/13 | Example | 56/56 | Reward + Video | 3 roster |
| MS | Hinds County | 2027 | Full | 13/13 | 13/13 | Select | 43/43 | Reward + Video | 3 roster |
| MT | Yellowstone County | 2027 | Full | 13/13 | 13/13 | Example | 30/30 | — | Guide only |
| NC | Mecklenburg County | 2027 | Full | 13/13 | 13/13 | Example | 79/79 | Reward + Video | 4 roster |
| ND | Cass County | 2027 | Full | 13/13 | 13/13 | Select | 34/34 | Video | 1 roster |
| NE | Douglas County | 2027 | Full | 13/13 | 13/13 | Example | 66/66 | Reward + Video | 3 roster |
| NH | Hillsborough County | 2027 | Full | 13/13 | 13/13 | Example | 28/28 | Video | 3 roster |
| NJ | Bergen County | 2027 | Full | 13/13 | 13/13 | Select | 36/37 | Reward | 5 county |
| NM | Bernalillo County | 2026 Ref | Partial | 8/13 | 8/13 | Example | 8/25 | — | 4 roster |
| NV | Clark County | 2027 | Full | 13/13 | 13/13 | Select | 88/90 | Reward + Video | 5 county |
| NY | Kings County | 2027 | Full | 13/13 | 13/13 | Select | 32/73 | — | 12 county |
| OH | Franklin County | 2027 | Full | 13/13 | 13/13 | Select | 115/115 | Reward + Video | 7 roster |
| OK | Oklahoma County | 2027 | Full | 13/13 | 13/13 | Select | 84/84 | Reward + Video | 3 roster |
| OR | Multnomah County | 2027 | Full | 13/13 | 13/13 | Select | 33/33 | — | 15 county |
| PA | Philadelphia County | 2027 | Full | 13/13 | 13/13 | Select | 59/73 | Reward + Video | 7 county |
| RI | Providence County | 2027 | Full | 13/13 | 13/13 | Select | 18/18 | — | 3 roster |
| SC | Richland County | 2027 | Full | 13/13 | 13/13 | Select | 48/48 | Reward + Video | 5 roster |
| SD | Minnehaha County | 2027 | Full | 13/13 | 13/13 | Select | 36/36 | — | Guide only |
| TN | Shelby County | 2027 | Full | 13/13 | 13/13 | Example | 68/68 | Reward + Video | 4 roster |
| TX | Harris County | 2027 | Full | 13/13 | 13/13 | Example | 140/140 | Reward + Video | 14 county |
| UT | Salt Lake County | 2027 | Full | 13/13 | 13/13 | Select | 49/49 | — | 4 county FFS |
| VA | Fairfax County · 20120 | 2026 Ref | Blocked | 0/13 | Blocked | Rules missing | 18/72 | — | 5 roster |
| VT | Chittenden County | 2027 | Partial | 10/13 | 13/13 | Select | 13/26 | — | Guide only |
| WA | King County | 2027 | Full | 8/8 | 8/8 | Example | 10 lists | Reward + Video | Apple Health |
| WI | Milwaukee County | 2027 | Full | 13/13 | 13/13 | Select | 37/37 | Reward + Video | 13 county |
| WV | Kanawha County | 2027 | Full | 13/13 | 13/13 | Select | 20/20 | — | 4 roster |
| WY | Laramie County | 2027 | Full | 13/13 | 13/13 | Example | 29/29 | Reward + Video | Guide only |

### How to interpret the gaps

Of 656 initially rendered insured cards across these 51 samples, 575 had
three annual values, 13 had three care-only values and 68 retained only
premium and limit endpoints. The counts include the eight historical lists.
These counts measure the visible cards. They do not measure enrollment or
the fraction of all plans with a verified negotiated price. In particular, a modeled visit can use
a disclosed benchmark where no provider-specific match exists.

| Area or capability | Evidence and behavior |
| --- | --- |
| Denver, CO | All 12 visible plans require a premium quote for this household. The starting scale covers care only. The $0 left endpoint means no paid care. No annual winner or premium split is shown. Two plans can still be compared manually. Entering $456.78 per month on the first plan yields $5,481 in rounded annual premiums, a featured estimate and separate scales for the remaining care-only cards. |
| District of Columbia | One of the first 13 needs a premium quote. Twelve have complete annual estimates. Care and annual scales are separate. The app identifies proposed rates and user quotes. |
| Hennepin, MN and Bernalillo, NM | The 2026 reference comparisons can price five and eight of the first 13 plans respectively for this basket. The remaining plans lack complete cost sharing for the selected services. They retain their premium and spending ceiling. |
| Chittenden, VT | Ten of 13 initial rows support the full routine example. All 13 support the simpler two-visit example. No 2027 provider prices match the county in the release. The clinic panel explains that limit and the other directory tabs remain available. |
| CT, MA, ME, VA | The 2026 reference rows have premium and limit information without the visit rules needed to compute a personal share. They show “Care excluded”. A missing cost is never entered as a zero-dollar visit. Standardized insurance examples remain available where supplied. The selected-plan bill and downloadable plan calculation need actual cost-sharing rules. |
| CT, IL, KY, MA, ME, MN, NM, VA | The catalog lacks a complete 2027 county comparison. Current information stays separate from older prices. CT has standard designs, IL has benefit and drug comparisons, KY has carrier and premium information, MA has ConnectorCare choices, ME has Clear Choice designs, MN has Silver benchmarks, NM has issuer designs and VA has county carriers and premium estimates. Some designs require a variant, ZIP, age or allowed amount. Quotes and published premiums keep their own labels. A tier average cannot fill in an individual plan price. |
| Bill examples and provider lookup | An automatic catalog bill requires a matching usable office rate with sufficient local observations. A facility-only, derived or unverified example is never silently applied. A selected benchmark, negotiated rate, quote and plan liability are different amounts. WA service-book and cash references, state hospital examples and local directory or pharmacy listings require their own underlying files. Local listings alone cannot establish network participation. |
| Drugs and programs | The Rx column records gaps in identification by year and plan. The absence of a file cannot establish exclusion. Catalog fill quantities, tier ranges and authorization rules depend on the supplied formulary. WA has its own drug lists and Apple Health. County, town, eligibility, enrollment and program-specific limits apply elsewhere. A guide alone cannot provide a plan comparison. |
| Examples and savings | The default selects the first costable routine example. The service book supports Mostly healthy. The catalog routine basket uses two visits and two lab lines. The survey adds visit counts only for supported office services. Examples show nonlocal samples and separate personal quotes. Reward terms, video eligibility, quality measures, subsidy variants, HSA rules, family accumulators and public benefits depend on their actual plan or jurisdiction. |
| Disclosure and product scope | WA renewal, workplace, cash, Apple Health resources, `llms.txt` and MCP links retain their source scope. The catalog keeps comparison files, explicit shortlist links, historical selection and state tools. A comparison selection and a saved household plan have distinct lifetimes. Neither authorizes enrollment. The [market inventory](nationwide-shared-ui.md#market-matrix) details negotiated-price gaps separately. |

## Audit checklist and regression coverage

| Checked surface | What was verified or corrected |
| --- | --- |
| Arrival and navigation | Fresh Chromium contexts, required ZIP choices, current-year information before historical opt-in, county and state navigation, age 40, primary tabs, keyboard traversal and mobile navigation. No household answer in ordinary navigation. |
| Household and storage | Single and multiple shoppers, public or workplace coverage, Medicare age transitions, income, savings and spending. Untouched starter care follows the active shopper. Changed services retain ownership and request reassignment when necessary. Restore, removal and opt-out are separately exercised. |
| Care | Shared starter buttons, searchable example dialog, editable selected services, category chips, individual code search, quantity steppers, assignment, prescription assumptions, blank care and explicit premiums only. Scores and plan costs update after edits. Repeated examples use the higher shared quantity for the same person and price. A separate personal quote stays separate. |
| National visit survey | Common validation of 2023 public survey cohorts, service type and sample sizes. Switching between median and 75th percentile counts replaces the alternative. The same two-visit basket was restored after toggling. No WA rate or benefit is imported. |
| Shopping and sorting | Shared scale, legend, featured composition ring, annual premium and estimated care breakdown, and bars for the visible plan rows. The leader is excluded from the ordinary list. Sort, filter, priorities, shortlist and comparison reflect the current selections. Partial rows keep known endpoints. Unknown limits never use the self-pay infinity arrow. |
| Costs and savings | Checked the endpoint positions against the dollar scale and accounted for the final estimate tick’s nine-pixel clearance near an endpoint, including on phones. Inspected rewards off and on, custom caps, video choices, quality and benefit indicators. Adjusted the compact dollar layout in the quote form. |
| Plan management | Selected-plan summary and enrollment reminder, expanded detail, deductible and out-of-pocket progress, benefit guides, comparison differences, print action and sharing. The selected plan survives guide navigation. |
| Estimator and local care | Bill selection, category search, quote entry, claim lines, negative plan share, clinic selection, distance controls, provider search and pharmacy access. Exact, inferred and historical joins, corruption, stale results, clinic gaps, saved care and local cash examples have targeted checks. |
| Secondary tools | Income screening, handbook options, drug searches and coverage warnings, guide and benefit tables, privacy, dialogs, transfer cleanup, offline download and rollback. Separate local checks cover QR, handoff, updates, installation, Medicare and hospital cash. |
| Accessibility and responsive views | Keyboard and screen-reader labels, visible controls, page overflow and browser accessibility rules. Compared first and matching shopping views at 1366, 768 and 390 pixels and exercised the CI market workflow at 1360, 768 and 360 pixels. |
| Verification boundary | One area per market plus Spokane for screenshots. Deeper interactions use selected areas, controlled inputs and local copies of public releases. No claim of exhaustive testing of every plan, device, network, screen reader, prescription, household, combination of choices or external site. |

[Rendered price checks](../tests/price-bars.cjs) run through
[market workflows](../tests/state-workflows.cjs) and the
[shared browser suite](../tests/shared-browser.cjs) in the
[browser workflow](../.github/workflows/browser.yml). Tests exercise
the real pages without a local private mirror. A second local pass against
the release mirror exercises extra price joins. The screenshots supplement
the checks with visual review. They are not CI snapshots of individual
carrier dollar amounts.
