# Five coverage choices and the 2027 Medicare release

The Washington calculator and national planner share one versioned Original Medicare reference. The existing Washington insurance, pharmacy and map releases remain independent.

## What to try

- Open [King County](http://127.0.0.1:8137/wa/king/) or [the US planner](http://127.0.0.1:8137/us/). Washington routes to the county calculator.
- Try ages 66 and 62 with household income in the US planner. Only the 62-year-old shops by default. Both count toward tax household size. For a 2027 comparison, the combined annual figure adds the other member’s estimated costs. Earlier Marketplace years stay separate.
- Change an untouched age from 65 to 64. The default returns to Marketplace. Choosing coverage explicitly keeps it selected through age edits. Anyone can select Medicaid or Original Medicare without entering income or a diagnosis.
- Try a provider ZIP, four visits, and the standard Plan G or F option. Enter a monthly supplement premium for a full premium total. Switch the visit to hospital outpatient to see the professional component. Add an ER visit or a prescription to see what is missing from the total.

| Person | Main buttons | Other, in order |
| --- | --- | --- |
| Under 65 | Marketplace, Workplace | Medicaid, Original Medicare, Uninsured |
| Under 65 within the income screen | Medicaid, Marketplace | Workplace, Original Medicare, Uninsured |
| 65 or older | Original Medicare, Workplace | Medicaid, Marketplace, Uninsured |

Washington calls Medicaid Apple Health and uses its existing plan, care and provider workflow. National Medicaid uses the state income guide. Selecting Medicaid alone does not imply zero spending. Workplace uses user-entered plan benefits and an explicit RateCommons lookup when a matching code is available. A median does not establish provider participation. A 65+ Marketplace shopper sees full prices and a note about Medicare. A 65+ employee sees a reminder to check which coverage pays first. Members saved under retired programs must choose a supported type before resuming estimates.

## Original Medicare inputs and limits

The calculator uses the following January 2027 sources. Keep the archives on the verified private data volume. The SHA-256 pins in [the builder](../scripts/medicare.py) reject changed inputs.

| Local archive | Source | Use |
| --- | --- | --- |
| `fees.zip` | [CMS PFREV27A](https://www.cms.gov/medicare/payment/fee-schedules/physician/national-payment-amount-file/pfrev27a) | Active standard non-QP rates, office or professional facility component |
| `rvu27a.zip` | [CMS RVU27A](https://www.cms.gov/medicare/payment/fee-schedules/physician/pfs-relative-value-files/rvu27a) | Geographic and multiple-procedure adjustments for the bundled therapy example |
| `core-zip27.zip` | [CMS carrier and locality ZIP file](https://www.cms.gov/files/zip/zip-code-carrier-locality-file-updated-11-19-2026.zip) | Provider ZIP5 and ZIP+4 mapping |
| `dme27.zip` | [CMS DMEPOS](https://www.cms.gov/medicare/payment/fee-schedules/dmepos/dmepos-fee-schedule/dme27) | Home ZIP, rural and non-rural rates, former competitive bidding areas |

[Annual Parts A and B amounts](https://www.cms.gov/newsroom/fact-sheets/2027-medicare-parts-b-premiums-deductibles) and [standard supplement benefits](https://www.medicare.gov/health-drug-plans/medigap/basics/compare-plan-benefits) live in [the shared calculator](../site/medicare.js). It assumes Medicare assignment, covered and medically necessary care, the entered Part B deductible balance, and one Part A benefit period. It models up to 90 inpatient and 100 covered skilled nursing days. Rental examples cover the first month. High-deductible supplements, eligibility determinations, prescription plans, Medicare Advantage and secondary payer coordination are outside scope.

[ER](https://www.medicare.gov/coverage/emergency-department-services) and outpatient hospital estimates exclude the facility bill. A [yearly wellness visit](https://www.medicare.gov/coverage/yearly-wellness-visits) and a routine physical are different selections. Preventive estimates assume eligibility and timing. Unmatched fees are excluded and marked incomplete. A selected supplement with a blank premium also gives a partial total. Washington Find Care links to Medicare Care Compare. Local listings do not verify assignment.

The local files contain 42,730 ZIPs in 50 states and DC. The ZIPs reference 107 physician localities and 227 equipment areas. A provider ZIP+4 is required for 482 split ZIPs. The calculator resolves geography in the browser. Washington falls back to county for visits if no ZIP is entered. Equipment needs a home ZIP.

For the 89 medical items in the US picker at ZIP 98101, 81 yield an amount under the stated assumptions, including three clinician-only examples. The routine physical is excluded. Seven have no complete mapped fee here — virtual visit, breast pump, vaginal delivery, cesarean delivery, IUD, combined scopes and home sleep study. These counts describe this catalog at this ZIP, not the percentage of claims covered. Actual bills can depend on the care setting, product, provider, and additional services.

## Automatic cash comparisons

Washington uses hospital machine-readable cash prices for all units at one named facility, preferring local examples. The comparison identifies hospital charges separately. With the current files, 69 of the 91 medical services including two extra Washington examples have such a benchmark. No automated price was found for the STI bundle, bundled physical therapy, chiropractic care, acupuncture, the CPAP kit and nine related supplies, continuous glucose monitor, walker, wheelchair, nebulizer, oxygen, allergy testing, flu vaccine and COVID vaccine. No manual retail price list is required.

For the 238 drugs in the shared catalog, 77 use Cost Plus Drugs examples and 161 use the existing NADAC-based pharmacy cost estimate with dispensing fee. The latter is a benchmark, not a retail offer. Part D remains separate. Outside Washington the new self-pay panel uses prescription benchmarks only. It needs local hospital cash files before it can show medical cash charges. A missing amount is never evidence of free care.

## Local build and checks

Use the existing WA site and code extracts and the pinned archives in `/mnt/benefitpredict/raw/wa-coverage-review`. Follow the project storage checks before any new large downloads. The builder reads the existing plain-language service list and prescription data. It excludes insurer rates and CMS descriptions. No state PDFs, state premium charts or national network ingestion are needed.

```sh
python3 -B scripts/medicare.py
python3 -B -m unittest discover -s tests -p test_wa_public_coverage.py
node --test tests/medicare.test.mjs tests/wa-cash.test.mjs
python3 -B scripts/wa_public_coverage.py --serve 8137
```

In another terminal with the local Playwright installation available, run the browser checks.

```sh
export TEST_ORIGIN=http://127.0.0.1:8137
export NODE_PATH=build/wa-flow/node_modules
export CHROME_BIN=/usr/bin/google-chrome
ALL_COUNTIES=1 node tests/wa-public-coverage.cjs
node tests/medicare-browser.cjs
node tests/national-browser.cjs
node tests/household-offline.cjs
node tests/household-cash.cjs
```

The generated `build/medicare-2027.1/US/{fees,care}.json` files stay out of Git and Pages. The preview serves the same versioned paths used on the data host. Before a website rollout, validate both files against the project terminology list, verify the data freeze with `python3 scripts/check_pages.py`, and check the published bytes and CORS headers from the website origin. Use a new release version for changes. Publication, release changes and any national bulk work require approval.
