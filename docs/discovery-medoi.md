# Maine regulatory filings and rating controls

Checked December 25, 2026. The [Bureau of Insurance filing list](https://www.maine.gov/pfr/insurance/legal/upcoming-hearings/public-access-to-aca-filings) and [July 15 proposal summary](https://www.maine.gov/pfr/insurance/sites/maine.gov.pfr.insurance/files/inline-files/2027-ratesummary.pdf) identify six individual filings. Public search results supplied the Bureau table text. Both the [state calculator instructions](https://www.maine.gov/pfr/insurance/consumers/health-insurance-for-individuals-and-families/rate-calculator-instructions) and the [SERFF landing page](https://filingaccess.serff.com/sfa/home/ME) returned HTTP 403 through the ordinary browser. The indexed instructions showed only 2025 and 2026 calculators. [Bulletin 493](https://www.maine.gov/pfr/insurance/sites/maine.gov.pfr.insurance/files/inline-files/493.pdf#page=1) describes filings with less than statewide availability.

All six tracking numbers agree with the [2027 CMS filing package](https://www.cms.gov/files/zip/urr-puf-2027.zip). These records carry an August 14 status date. The date and federal determination alone do not establish a purchasable plan or a final premium.

| Issuer | SERFF | Exchange evidence |
| --- | --- | --- |
| 48396 | ATEM-134962217 | 24 Anthem exchange designs with preliminary parent records labelled Off MP Twin |
| 96667 | HPHC-134972423 | 14 Harvard Pilgrim filings, 12 on the [issuer grid](https://www.harvardpilgrim.org/public/docs/2027-product-grid-me-ind-on) |
| 33653 | MECH-134922366 | 15 plans superseded by the [exchange withdrawal notice](https://www.coverme.gov/cho) |
| 11593 | HPHC-134972429 | Off-exchange HPHC Insurance Company |
| 90214 | UHLC-134927480 | Off-exchange UnitedHealthcare Insurance Company |
| 65667 | UHLC-134927524 | Off-exchange UnitedHealthcare of New England |

Save the [CMS county map](https://www.cms.gov/cciio/programs-and-initiatives/health-insurance-market-reforms/me-gra) and [federal curve](https://www.cms.gov/cciio/resources/regulations-and-guidance/downloads/final-guidance-regarding-age-curves-and-state-reporting-12-16-16.pdf#page=4) as `areas.html` and `curve.pdf` under `build/discovery-medoi`. Run `python -B -m scripts.discovery_medoi --out build/discovery-medoi/another-review` after the HPHC, RBIS and rate reviews. The diagnostic joins CMS worksheets on issuer, template and status date with submission IDs where present. The official map agrees with the 16 local county rating areas and all 128 preliminary Anthem offering records. Two HPHC IDs ending 0178 and 0179 remain unresolved.

The residual in cents subtracts the calibrated filing index times the area and age factors, rounded once, from an observed rate. Observations for 2026 use [the Maine SBE file](https://www.cms.gov/files/zip/mainesbepuf2026.zip) with [historical filings](https://www.cms.gov/files/zip/py2026-puf-20260327.zip). For 2027 they use the [preliminary CMS Plan Finder file](https://downloads.cms.gov/files/2026-10-20-synthesis.zip). The comparison covers all 51 age bands for every observed schedule.

| Year and product | Exact cents | Residual range in cents |
| --- | ---: | ---: |
| 2026 Anthem 071 | 8 / 2,040 | −20 to +25 |
| 2026 Harvard Pilgrim 031 | 5 / 3,570 | −22 to 0 |
| 2027 Anthem 071 | 194 / 2,040 | −38 to +25 |

The differences rule out using this formula as a substitute for a filed premium table. Leave 2027 Harvard Pilgrim rates and county eligibility unresolved. Preserve the preliminary Anthem values separately from approved rates.
