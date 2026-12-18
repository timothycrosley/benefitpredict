# Apple Health (Medicaid) plan comparison

[The comparison page](../site/wa/apple-health/) lets someone pick a Washington county, see the Apple Health integrated managed care plans offered there, compare their extra (value-added) benefits, and look up whether common services need prior authorization (PA) in each plan.

The comparison page leads with the essentials and collapses the rest:
- **Extra benefits:** each kind of benefit is one collapsed line saying how many plans offer it. Open it to see each plan side by side.
- **Prior authorization:** the section leads with a search box and six common services as quick picks, with all 22 services in "Show all".
- **Explanations:** the background paragraphs, the label legend and "About this comparison" are collapsed.

At 375×812 the page went from 11,925 px to 3,317 px tall.

## Data

The reviewed source is [scripts/apple_health.json](../scripts/apple_health.json). It is curated by hand. Every extra benefit, PA cell and plan phone number names a source with an https link, a short label and an as-of date. The date is a document's publication or effective date when it has one. Otherwise it is the date the page was checked. Run:

```bash
python3 scripts/apple_health.py --raw build/apple-health/raw
```

This validates the file and writes `site/wa/apple-health/data/plans.json`. It stops if a county is missing or appears in two regions, a plan or source id is unknown, a service lacks a cell for any plan, or a source has no date. `--raw` also checks the Wellpoint code statements against a `pdftotext -layout` copy of its list (`wlp-pa-services.txt`). Keep downloaded documents under the ignored `build/apple-health/raw/`. A new or changed data file changes the frozen checksum: update `SNAPSHOT` in `scripts/check_pages.py` once the review is final.

## Sources (reviewed 2026-12-17)

- Plans by county: HCA's [service area map](https://www.hca.wa.gov/assets/free-or-low-cost/19-0036-apple-health-service-area-map.pdf) and [matrix](https://www.hca.wa.gov/assets/free-or-low-cost/19-0038-apple-health-service-area-matrix.pdf), both January 2026. Five plans: Coordinated Care, CHPW, Molina, UnitedHealthcare Community Plan and Wellpoint (formerly Amerigroup). UnitedHealthcare is not offered in the Greater Columbia, North Central, Spokane or Southwest regions. The matrix PDF leaves UnitedHealthcare blank for Kitsap, San Juan and Yakima. The map places Kitsap (Salish) and San Juan (North Sound) in UnitedHealthcare regions and Yakima (Greater Columbia) outside one, so the regions follow the map.
- Extras: each plan's own value-added benefits page, checked 2026-12-17, plus HCA's [2026 comparison chart](https://www.hca.wa.gov/assets/free-or-low-cost/19-0084-apple-health-managed-care-plan-comparison-chart.pdf) (HCA 19-0084, 10/25) for amounts and items the plan pages leave out. UnitedHealthcare's page already describes 2027 changes. HCA had not posted a 2027 chart at review time. CHPW's page footer says it was last updated in October 2024.
- Prior authorization: Coordinated Care's member and provider PA pages; CHPW's 2026 medical/surgical (effective 2026-04-01) and behavioral (effective 2026-01-01) lists; Molina's 2026 Medicaid pre-service guide (effective 2026-01-01); UnitedHealthcare's list effective 2026-11-01 and its 2026 provider manual; Wellpoint's code list (updated 2026-02-11) and July 2026 provider manual. CHPW's quarterly change summaries through February 2027 add codes that don't change the services shown.

## In the county calculators

The calculator's UI stays as it was, with two additions:
- **Plan picker:** in **Estimate care costs**, the **Your plan** dropdown includes an **Apple Health (Medicaid)** group listing the plans offered in that county. Picking one shows its $0 cost-sharing rule, rewards, extra benefits, children's premiums, provider search link and phone number, and updates the care estimate with prior authorization rules, item guides (breast pumps, medical equipment, pregnancy programs, CGM supplies) and HCA's Preferred Drug List status (`site/wa/apple-health/data/pdl.json`, loaded on demand for prescriptions).
- **Eligibility notice:** when the existing screen in **Compare plans** finds someone likely eligible for Apple Health, a line after the eligibility notes names the county's Apple Health plans and links to the comparison page. The screen covers children under 19 up to 317% of the poverty line, a pregnant adult up to 215%, and adults up to 138%.

## Drug and supply lookup

Every Apple Health plan and fee-for-service use HCA's Apple Health Preferred Drug List, so one status applies to all Apple Health plans. Download HCA's weekly spreadsheet into `build/apple-health/raw/pdl/` and run:

```bash
python3 scripts/apple_health_pdl.py build/apple-health/raw/pdl/ahpdl.xlsx
```

This writes `site/wa/apple-health/data/pdl.json` (about 860 KB), which county calculators load on demand when an Apple Health plan is selected and a prescription is viewed. It has one row per product name with a status:

- **Covered:** no prior authorization.
- **Prior authorization:** HCA's PA column is `Y` or `C`.
- **Not covered:** coverage type `NC`, with HCA's reason, such as over-the-counter.
- **Varies by strength or form:** the product's versions differ.
- **Plan decides:** no coverage type, or a medical-benefit item whose PA HCA leaves to the plan.

Supplies outside the PDL itself (inclusion `N` or `B`) still carry HCA's coverage and PA columns. We use those and note that the plan may add rules. Compounding ingredients are left out. Each drug in the estimator's own list is matched by the exact NDC we price it with (`rx-identity.json`).

## Review rules

- Use only HCA pages and each plan's own documents. Paraphrase in our own words.
- Never copy CPT or CDT descriptor text. Plans' code lists include AMA descriptors: cite code numbers only.
- A service missing from a plan's list is "Not on list", not "No approval". Use "No approval" only when the plan states it. Use "Not stated" when the documents don't address the service.
- Keep the page neutral. Describe differences and link the sources. Don't rank plans or recommend one.
- Coverage outside the plans (dental care, nonemergency rides) is marked "Through HCA".

## Refresh

Plans change PA lists quarterly and extras each January. Re-download the documents, update the JSON and source dates, run the script with `--raw`, rebuild the PDL summary, run the tests (`node --test tests/*.test.mjs` and `uv run --with pytest pytest -q tests/test_apple_health.py`), then update `SNAPSHOT`. HCA posts a new PDL weekly and the kids' income standards each April. After changing `site/wa/king/*.js` or `family.css`, update their `?v=` hashes (first 10 hex digits of the file's SHA-256) and rerun `scripts/wa_pages.py` so county pages load the new files. Check HCA's [managed care page](https://www.hca.wa.gov/free-or-low-cost-health-care/i-need-medical-dental-or-vision-care/apple-health-managed-care) for a new map, matrix or comparison chart.
