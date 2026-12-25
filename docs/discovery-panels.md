# CommunityCare and University of Utah 2027 panel audit

Reviewed December 25, 2026. The primary backlog listed 25 Oklahoma plans with
371 county offerings and 12 Utah plans with 162 offerings, all without prices.
This audit adds evidence for the existing listings. It makes no pricing claims.

Reproduce in the isolated discovery checkout against the already retained
private files. Verify the storage mount and coordinate CPU and reads before
running the jobs serially. The scripts require ijson and DuckDB. Copy the
small pages referenced in `SOURCES` in `scripts/discovery_panels.py` to
the two ignored build directories, plus CommunityCare's disclosure page as
`files.html`. The pinned December 25 page hashes include volatile markup.
Do not substitute a newer response without reviewing the source changes.

```bash
root=/mnt/benefitpredict
cache="$HOME/.cache/benefitpredict/national-20261212/providers"
python -m unittest tests.test_discovery_panels
python -m scripts.discovery_panels OK "$root" "$cache" build/discovery-ok > build/discovery-ok/review.json
python -m scripts.discovery_panels UT "$root" "$cache" build/discovery-ut > build/discovery-ut/review.json
python -m scripts.discovery_ok_terms "$root" > build/discovery-ok/terms.json
```

The [2027 CMS Marketplace files](https://www.cms.gov/marketplace/resources/data/public-use-files)
identify each on-exchange base variant `01` by state, issuer and standard
component ID. Restrict to 2027 individual medical plans, then join network
and service area within the same issuer. All counties here are whole.
Network membership requires every corresponding HIOS base plan explicitly
listed in the 2027 issuer directory with its issuer-specific tier literal.
For local counts require a nonempty street, exact NPI, state, five-digit ZIP
and city against the private registry, clinician versus organization agreement,
and a registry county in that network's service area. This excludes some
legitimate sites with different primary registry addresses.

| Network | Plans | Offered counties | Counties matched | Clinicians | Facilities |
| --- | ---: | ---: | ---: | ---: | ---: |
| OKN001 Select Plus | 10 | 27 | 20 | 2,769 | 51 |
| OKN002 Ascension St. John Empower | 7 | 5 | 4 | 322 | 6 |
| OKN003 Saint Francis Network | 2 | 6 | 5 | 639 | 15 |
| OKN004 CommunityCare DPC | 6 | 9 | 8 | 1,999 | 36 |
| UTN001 Healthy Premier | 6 | 25 | 24 | 4,323 | 1,727 |
| UTN002 U Health Plus | 6 | 2 | 2 | 1,997 | 709 |

Counts are distinct within each network. Overlapping panels cannot be added.

## CommunityCare 98905OK

The [2027 marketplace grid](https://www.ccok.com/plans-and-coverage/Individual-and-Family/index.asp?planyear=2027)
confirms the four product/network pairs with explicit 2027 plan cards.
Use `data-network`, `data-hios` and `data-plan` together. Only the base ID
is shared by the cards' `00` and federal `01` variants. One federal title
spells Ascension as Ascenson, ID 98905OK0340005. Hold the other eight
cards outside exchange counts. The [directory index](https://secure.ccok.com/json/index.json)
points to repeated plan summaries and a December 3 provider panel.
Use `HIOS-PLAN-ID` with the exact `PREFFERED` spelling. The many summary URL
variants and older marketing names are unsuitable as standalone identifiers.
The panel report includes the federal SBC URLs.

The [issuer disclosure](https://www.ccok.com/Price-Transparency/Machine-Readable/)
links a single [individual HMO file](https://regpricing.ccok.com/2026-12-06_communitycare-of-oklahoma_hmo-individual_in-network-rates.zip)
dated December 6, with December 7 in the header. Its only network label is
`CommunityCare Network`. The identifier is an EIN. All 1,378 raw group, typed
EIN and NPI triples match normalized references exactly. For 15 target CPT
codes the audit keeps professional fee schedule terms with blank modifiers,
no specified place of service and one amount per billing organization and
code. It requires exact organization, county, city, role, amount and code
in the compact practices plus a clinician on the explicit HIOS panel
whose taxonomy agrees with that role. There are 176 plan-county leads,
1,346 plan-county-code leads across 13 codes and 109 plan-counties with at
least three billing IDs for one of those codes. These are scenario totals
assuming common product pricing. They do not establish that each product
uses every term. Keep DPC benefits and other product exceptions separate.

An optional raw audit resolves the missing setting and expiry in the first
report. Verify the 166,845,416-byte archive digest and stream the single
7,861,618,815-byte member to end with ijson and ZIP CRC verification.
A previous line-oriented sample failed on extra JSON in a physical line.
Count every class and require one CPT object for each of the 15 target
codes. The 31,106 provider-group, code and cent-amount tuples exactly match
normalized data including multiplicities. All have one shared signature,
outpatient professional FFS fee schedule with CPT version 2023 and expiry
9999-12-31. There are no modifiers or service-code fields. Setting is
therefore known. Do not infer POS 11. The generic network scope and the
applicability of December terms to 2027 contracts remain open.

## University of Utah 42261UT

The [issuer index](https://doc.uhealthplan.utah.edu/individual/json/42261_UT_index.json)
links the [2027 roster](https://doc.uhealthplan.utah.edu/individual/json/42261_UT_Plans_2027.json).
All 12 federal names, IDs and SBC URLs match. Use the roster tier labels
`PREMIER` and `U-HEALTH-PLUS` to distinguish networks within product
42261UT006. The provider file uses `PREFERRED` for both. Of 23,378
provider records updated December 6 or 11, some list both panels.
Grand County 49019 lacks a qualifying local match in this stricter check.

The [issuer disclosure page](https://uhealthplan.utah.edu/interoperability/machine-readable-data)
still points to the [December 1 index](https://doc.uhealthplan.utah.edu/machine-readable-data/TIC_MRF/u-of-u-health-plans_index.json)
already in inventory. Each 16-character HIOS ID maps to one of two
in-network files by removing the federal variant hyphen. All 12 base
`00` entries are marked individual, but all 12 `01` and 36 remaining
variants are marked group. Both linked archives still returned HTTP 404
on December 25. Keep the network and directory evidence, hold pricing and
recheck the next published index. Do not substitute the First Health or
group PPO files.


## Private Oklahoma review rows

For the authorized private handoff only, set `umask 077` and rerun the OK
panel command with `--private` after verifying `terms.json`. This requires
the pinned raw audit and creates `verified.csv` exclusively in the specified
private folder. Do not share the file externally. The key is network, plan ID,
county, code, role, provider group ID, NPI and cents. There are 7,337 unique
rows from 175 clinicians and 182 groups. Only city and ZIP corroborate the
local registry address. The file excludes street addresses and raw tax IDs.
Other matched local panels and unresolved restrictions are separate fields.
No plan is assumed to have exclusive participation.
