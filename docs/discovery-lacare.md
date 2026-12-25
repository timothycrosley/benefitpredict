# Los Angeles County individual market review

Run `python -B -m scripts.discovery_lacare` in the isolated checkout with
private reference data available. This offline audit writes only
`build/discovery-lacare/audit.json`. Check the storage mount first.
Run `python -B -m unittest tests.test_discovery_lacare` on synthetic records.

The five individual HIOS IDs in the 2027 exchange catalog match CMS filing
URR-92815CA-2027-10 by ID and metal. All 493 Los Angeles ZIP codes match
the prior [CMS California file](https://www.cms.gov/files/zip/californiasbpuf2026.zip)
for CAS001. That file names one network, L.A. Care Covered CAN001. The
[October Plan Finder archive](https://downloads.cms.gov/files/2026-10-20-synthesis.zip)
has only four older off-exchange rows for the issuer. No 2027 network ID
can be deduced from those rows.

On December 25 the [issuer portal](https://transparency.lacare.org/) and its
[public directory](https://lac-transparency-prod.s3.amazonaws.com/) were
saved locally as `portal` and `latest`. The XML listing is truncated.
It still matches the first page in the December 20 archive. The six retained
October commercial indexes have 342 groups, each with an individual Covered
California entry and a direct entry sharing the 13-character ID
`92815CA001000`. Each of the five real plans needs one more digit. The 472
distinct indexed files point to issuer paths that differ from the portal.
Filename association is weaker than verified content at both URLs.

The audit selects files in order of positive dollar entries per byte from
the previous validation. Limits of 45 and 52 decimal MB apply separately
to S and G filenames. Two selected files fall outside the visible directory
page, leaving 98 with matching file size and archived SHA-256. It only
counts unmodified institutional CPT or HCPCS entries with one group, one
organization NPI, a county registry match, matching index and file dates,
and no observed price conflict on organization and code. It excludes bundled
and conditional payments. An optional hospital identity check uses the
separate county crosswalk. The registry digest comes from the prior audit.
The remaining 749 organization and code combinations span 129 codes in 13
files. There are 348 derived observations, 400 fee schedules and one
negotiated observation. Hospital identity corroborates 344 of the 749.
All have an open-ended expiration sentinel. None establishes a 2027
contract. No values, NPIs, or public data changes are produced.
