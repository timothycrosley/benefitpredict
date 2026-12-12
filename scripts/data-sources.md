# Public data review

King County, Washington · December 11, 2026. Entries include different products from the same publisher. This list records the scope of the review and the reasons for keeping some sources out of personal estimates.

## Plan ratings, surveys and benefit checks

See [matching rules and known exceptions](marketplace.md).

Source | Scope or limitation
---|---
[CMS nationwide quality ratings](https://www.cms.gov/marketplace/about/health-insurance-quality-initiatives/downloads) | 23 of 52 plans for 2027 have a verified product type match, 22 have issuer context only and 7 lack a match.
[CMS QHP enrollee survey](https://www.cms.gov/marketplace/about/health-insurance-quality-initiatives/downloads) | Survey scores are group-level measures. Check the survey year and sample size.
[CMS Washington state exchange files](https://www.cms.gov/marketplace/resources/data/state-based-public-use-files) | The 2026 files support 705 checks across 235 variants. Four cases exceed the filed limits.

## Local hospitals, clinicians and health centers

See [local data methods](community.md).

Source | Scope or limitation
---|---
[Washington facility-fee reports](https://doh.wa.gov/data-and-statistical-reports/healthcare-washington/hospital-and-patient-data/hospital-financial-data/hospital-facility-fees) | Use the disclosed clinic and visit counts only. An individual visit may be billed differently.
[CMS Hospital General Information](https://data.cms.gov/provider-data/dataset/xubh-q36u) | King County has 21 rows and 15 numeric ratings in the checked release. Ratings can span campuses. Keep unrated hospitals visible.
[Washington DOH hospital financial assistance](https://doh.wa.gov/data-statistical-reports/healthcare-washington/hospital-and-patient-data/hospital-patient-information-and-charity-care) | Confirm service date, hospital tier, income rules, eligible charges and separate clinician bills. Never subtract unapproved aid.
[Washington hospital charity care tiers](https://doh.wa.gov/sites/default/files/2022-10/HospitalTierListing.pdf?uid=636db16ab8beb#page=1) | Use the current version linked by DOH and reconcile renames. Store the source date.
[CMS Doctors and Clinicians national file](https://data.cms.gov/provider-data/dataset/mj5m-pzi6) | Medicare enrollment and practice records cannot establish marketplace contracts or appointment availability.
[HRSA health center service delivery sites](https://data.hrsa.gov/data/download) | Check service type and site hours. Ask about income-based discounts and eligibility.
[CMS hospital quality datasets](https://data.cms.gov/provider-data/topics/hospitals) | Use reporting dates, denominator, direction and suppression codes. Avoid a proprietary composite score.

## Hospital price files

See [hospital price matching](hospital_prices.md).

Source | Scope or limitation
---|---
[Swedish and Providence hospital file directory](https://www.swedish.org/cms-hpt.txt) | 32 matching codes. Several Swedish campuses share the same file. Confirm the exact location.
[Overlake hospital file directory](https://www.overlakehospital.org/cms-hpt.txt) | 32 matching codes. Confirm setting and insurer network before using any amount. The download is not a stable static filename.

## Prescription identity and survey scenarios

See [drug checks and visit counts](rx_and_meps.md).

Source | Scope or limitation
---|---
[NLM RxNorm and RxTerms](https://lhncbc.nlm.nih.gov/RxNav/information/FAQs.html) | Check NLM source restrictions and rate limits. Never send a user’s medicine list to a third-party lookup service.
[FDA National Drug Code directory](https://open.fda.gov/apis/drug/ndc/download/) | A listed NDC does not prove FDA approval, availability or plan coverage.
[FDA Orange Book](https://www.fda.gov/drugs/drug-approvals-and-databases/orange-book-data-files) | Match dosage form, route, strength and therapeutic equivalence. Avoid automatic substitutions or extending to biologics.
[AHRQ Medical Expenditure Panel Survey](https://meps.ahrq.gov/mepsweb/data_stats/download_data_files.jsp) | National visit counts among people who used the specified service. Zero-visit cases are excluded. Only aggregate results for at least 100 respondents are published.

## References for people comparing care

The site links to these tools. No user inputs are passed to their search forms.

Source | Scope or limitation
---|---
[Washington HCA prescription savings and ArrayRx](https://www.hca.wa.gov/free-or-low-cost-health-care/get-help-paying-prescriptions) | No open store-price feed verified. A discount-card purchase can bypass deductible credit.
[Washington Health Alliance Community Checkup](https://wahealthalliance.org/wp-content/artifacts/community-checkup/community-checkup.html) | Confirm access and reuse. Verify population, payer mix and reporting year. Link first.
[Washington HealthCareCompare provider quality](https://www.wahealthcarecompare.com/provider-quality-search) | Practice ratings and CMS hospital ratings use different scales. Missing ratings do not indicate poor care.
[Washington HealthCareCompare procedure search](https://www.wahealthcarecompare.com/procedures) | No supported bulk export and redistribution terms verified.
[Washington OIC clinics and hospital care](https://www.insurance.wa.gov/insurance-resources/health-insurance/health-insurance-coverage/health-clinics-and-hospital-care) | Confirm each clinic’s service area and eligibility. Avoid promising free care.

## Limited access or separate permission needed

The [Form A check](hospital_prices.md) accepts authorized local files. Use the state credential search directly. For prevention, the workflow monitors the public schedule and recommendation tables instead of importing clinical logic.

Source | Scope or limitation
---|---
[Washington Provider Network Form A](https://app.leg.wa.gov/WAc/default.aspx?cite=284-170-280) | The portal limits reuse. No roster is redistributed.
[Washington provider directory requirements](https://apps.leg.wa.gov/WAc/default.aspx?cite=284-170-260) | Public access does not establish permission for bulk reuse.
[Washington provider credentials](https://data.wa.gov/health/Health-Care-Provider-Credential-Data/qxh8-f4bd) | Normalize license formats and check Washington restrictions on lists of individuals. Do not publish private addresses.
[WA All-Payer Claims Database releases](https://www.wahealthcarecompare.com/data-products) | Release upon request is listed at $2,000. Standard de-identified products do not identify both payer and provider. Confirm permitted outputs.
[USPSTF Prevention TaskForce API](https://www.uspreventiveservicestaskforce.org/apps/api.jsp) | Secure approval and review content terms. Plan rules, timing and billing still matter.
[CDC immunization decision support](https://www.cdc.gov/iis/cdsi/index.html?CDC_AA_refVal=https%3A%2F%2Fwww.cdc.gov%2Fvaccines%2Fcdsi%2Findex.html) | The site checks public CDC tables for changes. Personal vaccine decisions require more than age alone.
[Washington SERFF filing access](https://www.insurance.wa.gov/insurers-regulated-entities/rate-and-form-filing/search-company-filings-serff-filing-access) | Search access differs from bulk permission. Verify the final approved contract and effective date.

## Historic files excluded from current comparisons

These files cannot establish today's price or quality.

Source | Scope or limitation
---|---
[Archived Washington facility claims costs](https://data.wa.gov/Health/WA-APCD-Quality-and-Cost-Summary-Report-Facility-C/tw6a-23eg) | Catalog data updated in September 2018. Do not use for current pricing.
[Archived Washington county claims costs](https://data.wa.gov/Health/WA-APCD-Quality-and-Cost-Summary-Report-County-Cos/4rfn-62je) | Catalog data updated in September 2018. Do not inflate into a current quote.
[Archived Washington practice quality](https://data.wa.gov/d/ebwb-9rx9) | Catalog data updated in September 2018. Exclude from current ratings.
[Archived Washington hospital quality](https://data.wa.gov/d/q3qk-yy3p) | Catalog data updated in September 2018. Use CMS for current comparisons.

## Other populations and benchmarks

These sources cannot fill missing marketplace prices, denial rates or network data.

Source | Scope or limitation
---|---
[RAND employer price transparency studies](https://employerptp.org/studies/) | Employer claims, varying years and payer mix. Verify terms and sample size. Avoid using in the quote.
[Washington hospital discharge data, CHARS](https://doh.wa.gov/data-and-statistical-reports/healthcare-washington/hospital-and-patient-data/hospital-discharge-data-chars) | Billed charges differ from allowed amounts. Use aggregate public releases only unless authorized.
[CMS Medicare outpatient hospitals](https://data.cms.gov/provider-summary-by-type-of-service/medicare-outpatient-hospitals) | Medicare population and fee rules differ. No automatic substitution for a missing private rate.
[CMS Procedure Price Lookup](https://developer.cms.gov/ppl-api/) | Verify current API status and code terms. Keep Medicare figures separate.
[CMS durable medical equipment fee schedules](https://www.cms.gov/medicare/payment/fee-schedules/dmepos/dmepos-fee-schedule) | Use as a units check. Medicare rates are not marketplace rates.
[CMS clinical laboratory fee schedule](https://www.cms.gov/medicare/payment/fee-schedules/clinical-laboratory-fee-schedule-clfs) | Treat as a Medicare benchmark only. Verify code-description licensing.
[CMS national correct coding edits](https://www.cms.gov/medicare/coding-billing/national-correct-coding-initiative-ncci-edits/medicare-ncci-procedure-procedure-ptp-edits) | Medicare edits are not universal. Check modifier rules and CPT redistribution terms before importing.
[Apple Health fee schedules and billing guides](https://www.hca.wa.gov/billers-providers-partners/prior-authorization-claims-and-billing/provider-billing-guides-and-fee-schedules) | Medicaid reference only. Avoid applying these rates to marketplace plans.
[CDC PLACES](https://www.cdc.gov/places/about/index.html) | Area estimates cannot predict an individual’s health or utilization.
[CMS provider directory API guidance](https://www.cms.gov/initiatives/burden-reduction/overview/interoperability/frequently-asked-questions/provider-directory-api) | Do not assume a Medicaid or Medicare directory applies to the exchange.
[CMS machine-readable QHP provider and drug rules](https://www.qhpcertification.cms.gov/QHP/applicationmaterials/Machine-Readable-Data) | Federal exchange scope. Verify actual Washington product coverage before use.
[Medicare pharmacy network files](https://data.cms.gov/provider-summary-by-type-of-service/medicare-part-d-prescribers/monthly-prescription-drug-plan-formulary-and-pharmacy-network-information) | Part D participation does not establish ACA marketplace participation. Review terms first.
[Washington prescription drug price transparency](https://www.hca.wa.gov/about-hca/programs-and-initiatives/clinical-collaboration-and-initiatives/prescription-drug-price-transparency) | Manufacturer or aggregate prices are not what a pharmacy will charge a member.
[CMS medical loss ratio public files](https://www.cms.gov/marketplace/resources/data/medical-loss-ratio-data-systems-resources) | Medical loss ratio is not a claim approval rate. Exclude from ranking.
[CMS rate review files](https://www.cms.gov/marketplace/resources/data/rate-review-data) | Use state-approved premiums in estimates. Proposed rate changes do not predict individual renewals.
[KFF marketplace denial analysis](https://www.kff.org/patient-consumer-protections/claims-denials-and-appeals-in-aca-marketplace-plans-in-2024/) | The 2024 analysis covers HealthCare.gov markets. Washington has its own platform.

## Methodology, reference materials and future checks

Use these alongside primary filings. Keep aggregate complaints, appeals and prior authorization separate.

Source | Scope or limitation
---|---
[CMS hospital price transparency schema and validator](https://github.com/CMSgov/hospital-price-transparency) | Hospitals publish different arrangements for a service. Separate packaged, technical, professional and facility prices before comparing.
[CMS rules for allowed amount distributions](https://www.cms.gov/files/document/mln7215754-hospital-price-transparency.pdf#page=4) | Conditional reporting. A rate is not a whole episode. Do not manufacture a distribution for fixed charges.
[Washington Attorney General charity care guide](https://www.atg.wa.gov/charitycare) | Hospital assistance does not necessarily apply to independent medical groups.
[OIC network filing resources](https://www.insurance.wa.gov/insurers-regulated-entities/rate-and-form-filing/network-access-filing) | A carrier may use several networks. Require exact product, network and effective date.
[Washington DOH pharmacy and health facility maps](https://doh.wa.gov/data-and-statistical-reports/data-systems/geographic-information-system/downloadable-data-sets) | Pharmacy archive timestamps are from 2024. Verify against current sources. License or location alone never proves participation.
[King County sliding-scale health center directory](https://cd.kingcounty.gov/en/dept/dph/health-safety/disease-illness/tuberculosis/testing/federally-qualified-health-centers) | The directory is linked from a tuberculosis resource. Confirm that a site provides the service needed.
[WA claims pricing methodology](https://www.wahealthcarecompare.com/how-medical-service-prices-are-calculated) | Commercial mix includes employer plans. This is not an individual’s marketplace price. Never add a facility fee twice.
[AHRQ MEPS household data tools](https://datatools.ahrq.gov/meps-hc/) | Broad groups can hide severity. Do not present as personal clinical advice.
[MedlinePlus Connect](https://medlineplus.gov/medlineplus-connect/web-service/) | Follow attribution and licensing. Prefer static reviewed links and avoid passing personal selections.
[Washington state hospital GIS](https://geo.wa.gov/datasets/WADOH%3A%3Ahospitals/about) | A map point does not establish emergency capabilities, network status or billing class.
[CMS Hospital All Owners](https://data.cms.gov/provider-characteristics/hospitals-and-other-facilities/hospital-all-owners) | Ownership does not establish whether a particular office bills a facility fee.
[Census Gazetteer files](https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.2025.html) | A ZIP centroid gives an approximate distance. ZIP codes can span counties. Verify each selling area.
[CMS financial assistance guide](https://www.cms.gov/initiatives/your-patient-rights/medical-bill-rights/get-help/guides-resources/apply-financial-assistance) | Keep billing assistance distinct from appealing an insurance determination.
[Washington Health Benefit Exchange enrollment](https://www.wahbexchange.org/about-the-exchange/reports-data/enrollment-reports-data/) | Avoid complaint-rate calculations unless entity, market, enrollment period and geography all match.
[Washington independent review decisions](https://fortress.wa.gov/oic/consumertoolkit/search.aspx?searchtype=indrev) | Only escalated cases appear. No case details or personal narratives should be imported.
[Washington prior authorization reporting](https://www.insurance.wa.gov/insurers-regulated-entities/data-calls-and-reporting/prior-authorization-data-reporting) | Do not reverse-engineer carrier identities or label preapproval as claim denial.
