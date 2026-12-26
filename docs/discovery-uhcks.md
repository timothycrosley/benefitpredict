# Kansas UHC admission review

After SSD checks run `python -B -m scripts.discovery_uhcks` and
`python -B -m unittest tests.test_discovery_uhcks`. The internal review
is stored at `build/discovery-uhcks/review.json`. Hospital enrollment
queries and source digests are included. The prior matches are a subset
of directory records. An omitted NPI does not prove exclusion.

On December 25, 2026 all 1,664 current plan and county keys were empty.
Seven counties covering 112 combinations were on hold for unverified
billing organizations. Of the 29 linked NPIs in the retained Kansas
admission extract, 14 were local Type 2 organizations. Seven lacked
registry county. No local organization combined a singleton provider
group, one TIN, one billing label and agreement with the legal name.

[Medicare enrollment](https://catalog.data.gov/dataset/hospital-enrollments-39bf3)
queries by NPI and separately by CCN returned identical results in
three cases. The [CMS hospital measures](https://data.cms.gov/provider-data/dataset/nrdb-3fcy)
cover 2025. They report past service evidence only.

- Great Bend, CCN 170191, Barton County, reported SM_7 Yes and PC_02
  sample 83. UHC group 1123 uses an unrelated name.
- Atchison, CCN 171382, Atchison County, reported SM_7 Yes and no
  PC_02 sample. The two sources spell Raven Hill differently. UHC group
  1245 and another group for this NPI use two unrelated names.
- Holton, CCN 171319, Jackson County, has an abbreviated billing label.
  Both measures were unavailable.

The retained matched directory includes four Kansas sites. Kansas
Medical Center, Saint Luke's South and Kansas Heart reported no inpatient
labor or delivery on SM_7. Sedan reported unavailable. The same explicit
negative appears for the Missouri facilities Hedrick, Mercy Carthage and
Wright. Exclude their delivery leads pending contrary service evidence.
No prices were added.
