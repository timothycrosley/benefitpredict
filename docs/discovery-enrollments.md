# Hospital identity checks across six states

Reviewed December 25, 2026. After SSD verification run
`python -B -m scripts.discovery_enrollments` and
`python -B -m unittest tests.test_discovery_enrollments`. The private
manifest at `build/discovery-enrollments/links.json` records the 18
[CMS Hospital Enrollments](https://catalog.data.gov/dataset/hospital-enrollments-39bf3)
queries, SHA-256 digests, two Louisiana NPI Registry responses and
the retained CMS hospital roster digest. Each input file uses its exact
query key with the JSON extension. Louisiana registry files use the
NPPES- prefix. The current CMS API can change after a new release.

## Reusable checks

1. Query the [CMS dataset](https://data.cms.gov/provider-characteristics/hospitals-and-other-facilities/hospital-enrollments)
   by NPI and independently by CCN, preserving leading zeros, letters,
   all matches and empty results. A bounded state response can also
   check both identifiers within that state. Keep each enrollment ID,
   legal business name, DBA, practice role, full address and multiple
   NPI flag. A positive match requires both identifiers in one enrollment.
2. Review the [CMS enrollment guide](https://data.cms.gov/sites/default/files/2026-07/Hospital_Data_Guidance.pdf)
   for exceptions. Appendices C and D specify separate additional NPI and
   additional address tables. Each references the enrollment ID. Neither
   identifies which secondary NPI practices at each additional address.
   Preserve separate lists. Never multiply these tables together as
   evidence of a contracted site. The review used the main file only.
   Grouping by DBA, shared address or PAC ID loses distinct roles.
3. Compare the active [NPPES organization record](https://npiregistry.cms.hhs.gov/)
   and any additional locations with the Medicare site and directory.
   Address checks normalize common street abbreviations, punctuation and
   the numeral one. They do not drop directionals or substitute a PO box.
   The address field compares the CMS hospital roster to the enrollment
   row independently of whether the target NPI agrees.
4. Keep tax corroboration separate. The [CMS hospital transparency FAQ](https://www.cms.gov/files/document/hpt-policy-faqs-june-2026.pdf)
   describes the EIN in the file naming convention and Type 2 NPI lists
   for hospital and hospital-unit taxonomies. Match the exact facility
   entry in its cms-hpt.txt, filename or response disposition, physical
   location and header NPIs when available. An EIN may represent several
   sites. See [Missouri checks](discovery-uhcmo.md) for an actual clinic
   and hospital collision. The [IRS exempt organization extracts](https://www.irs.gov/charities-non-profits/exempt-organizations-business-master-file-extract-eo-bmf)
   can corroborate a nonprofit EIN and filing name. The [IRS file guide](https://www.irs.gov/pub/irs-soi/eo-info.pdf)
   places records by filing address, which may differ from the hospital
   state. Seven state file HEAD responses showed December 7 modification
   dates without content lengths. No tax data files were transferred.
5. No enrollment establishes payer participation, contract scope or
   allowed prices. Keep the original billing group, NPI, EIN, product,
   location, setting, class and effective dates together. Preserve
   contradictory business names as unresolved.

## Findings

- In Missouri, 214 enrollment rows give 24 exact NPI and CCN combinations
  among 26 reviewed hospitals. The Pemiscot record supplies a new rural
  emergency hospital CCN after conversion. St Louis Children's lists a
  different NPI with the multiple NPI flag. Hedrick maps to 261321 and
  its full street. North Hospital maps to Smithville. A Columbia NPI
  also appears in Jefferson City.
- In Louisiana, both active NPIs for St Helena have the same critical
  access taxonomy and registry address. The [main enrollment](https://data.cms.gov/data-api/v1/dataset/f6f6505c-e8b0-4d57-b258-e2b94133aaf2/data?filter%5BCCN%5D=191300&size=10)
  names 1588614036. The [other NPI](https://data.cms.gov/data-api/v1/dataset/f6f6505c-e8b0-4d57-b258-e2b94133aaf2/data?filter%5BNPI%5D=1013068808&size=10)
  identifies swing-bed unit 19Z300 only. Do not transfer admissions.
- Texas CCN 450876 identifies a different Lubbock NPI and legal form.
  Ward differs on the street suffix. Jacksonville has a regular and
  swing-bed enrollment at one street. This cannot rule out Palestine.
- In Tennessee, Hardin is a main location. Hickman has a separate
  swing-bed enrollment under the same NPI.
- Alabama Springhill and Nebraska Methodist and Bellevue each returned
  the same single main-location row by NPI and by CCN. Methodist has a
  multiple NPI flag. All three streets and ZIPs agree with the roster.
