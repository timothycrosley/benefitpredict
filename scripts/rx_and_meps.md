# Prescription identities and survey visit counts

Run these from the repository root. The first command uses the same `BENEFITPREDICT_CACHE_DIR` as the preceding full site build. The second runs independently.

```sh
uv run --frozen python scripts/rx_identity.py
uv run --frozen python scripts/meps.py
uv run --with pytest pytest tests/test_rx_sources.py
node --test tests/meps.test.mjs tests/rx.test.mjs
```

Both scripts write aggregate or catalog JSON to `site/wa/king/data/`. Review the snapshot changes before publishing. The browser loads the entire static files from the site. External lookups happen during the build using public catalog codes. Visiting the ArrayRx or other reference links is optional. These links carry no medication, plan, location or referrer.

## Prescription identity

1. `rx_identity.py` reads the cached CMS NADAC CSV under `raw/reference/nadac.csv`. It matches the exact NADAC description specified by each catalog entry. Refresh the survey in the main build before refreshing these cross-checks.
2. It streams the [openFDA NDC directory](https://open.fda.gov/apis/drug/ndc/download/), normalizes the three labeled segments to the 11-digit billing format and checks package codes against the survey. The script excludes samples, unfinished products and records outside their marketing dates on the directory's update day. Each medicine uses one example package from the most recent matching survey week, with ties broken by largest NDC. This is reproducible and says nothing about local stock, dispensing frequency or insurance coverage.
3. It checks the example package against the [RxNorm NDC status endpoint](https://lhncbc.nlm.nih.gov/RxNav/APIs/api-RxNorm.getNDCStatus.html). Requests are sequential at fewer than five per second with retries. For an interrupted run, use `--cache /path/to/fresh/directory` to resume the same day. Start each new refresh with an empty directory to avoid stale data. The default is a new temporary directory.
4. It compares dosage form and pricing unit for tablets and capsules. Simple liquid or cream packages get a volume or mass check including nested carton quantities. Unresolved package sizes are flagged. A manufacturer's bottle may hold multiple fills. The price remains the catalog's national estimate across NDCs. The example package is evidence for checking the identity, not a pharmacy quote or an instruction to dispense that amount.
5. The [FDA Orange Book](https://www.fda.gov/drugs/drug-approvals-and-databases/orange-book-data-files) check uses active prescription listings. Each suggested pair must already be linked in the catalog, have matching RxNorm names without the brand suffix, pass unit and form checks, and match a generic ANDA to a brand NDA with one shared ingredient, form, oral route, strength and complete A-rated equivalence code. The file date comes from the products.txt ZIP member. This intentionally omits complicated formulations and biologics. Only paired matches can be used by the optional annual substitution scenario. A pharmacist must still verify the actual prescription and dispensed product.
6. The [Washington HCA program](https://www.hca.wa.gov/about-hca/programs-and-initiatives/prescription-drug-program/how-participate) and [ArrayRx](https://arrayrxcard.com/) are manual cash-price comparisons. No discount-card price is assumed.

The initial snapshot matched an example FDA package and active RxNorm concept for 233 of 235 named medicines. Cymbalta and Colcrys had no eligible package match. There were 44 matched pairs and 33 package sizes flagged for review. Before release, investigate any large drops in coverage or changes to matched pairs. The script stops on missing source files, API failures or an unexpectedly small result. The site disables substitution when the snapshot is missing.

This project uses public data from the U.S. National Library of Medicine, part of NIH and HHS. NLM bears no responsibility for this application and does not endorse or recommend it. See the [RxNav terms](https://www.lhncbc.nlm.nih.gov/RxNav/TermsofService.html).

## National office-visit examples

`meps.py` uses the 2023 AHRQ Medical Expenditure Panel Survey public-use files. It joins [conditions HC-249](https://meps.ahrq.gov/data_stats/download_data_files_detail.jsp?cboPufNumber=HC-249) to [condition-event links HC-248I](https://meps.ahrq.gov/data_stats/download_data_files_detail.jsp?cboPufNumber=HC-248I) on DUPERSID and CONDIDX. It keeps EVENTYPE 1 and joins [office visits HC-248G](https://meps.ahrq.gov/data_stats/download_data_files_detail.jsp?cboPufNumber=HC-248G) on DUPERSID and EVNTIDX. The fixed-width column positions come from the Stata import statements on those pages. Check all positions, classifications and the annual person weight when changing years.

Each cohort counts distinct visits per person for the selected three-character ICD-10-CM code and physician specialty. We require SEEDOC_M18 equal to 1. Primary care approximates DRSPLTY_M18 codes 6, 8 and 14. Cardiology uses 3 and orthopedics uses 20. Cases with nonpositive PERWT23F or no matching visit are excluded. Median and 75th percentile use the smallest integer reaching that cumulative fraction of the person weights. Counts are unweighted respondent sample sizes. The 100-person cutoff is a display choice. We did not estimate design-based confidence intervals.

These estimates describe U.S. users of the selected services across ages and insurance types. They exclude people with zero visits and omit other providers, medication and testing. One encounter can contribute to several conditions. The app lets people adjust the counts and switch percentiles. Only aggregate estimates are persisted. No individual records, identifiers or event links are included.
