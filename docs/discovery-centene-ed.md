# Centene emergency department evidence

Private review dated December 25, 2026. Run
`python -m scripts.discovery_centene_ed` with the retained street,
registry, DAC, hospital, panel and acute projections. This reads the
small extracts and their pinned manifests. It does not rebuild the
underlying national directories or source disclosures.

The retained [CMS Hospital General Information](https://data.cms.gov/provider-data/dataset/xubh-q36u)
file marks emergency capability by Facility ID. The prior CMS and NPPES
hospital street match supplies the CCN for that join. The issuer's
December 11 preferred facility and individual records must independently
identify the same 2027 plan set and physical street. Of 92 hospital
records across IN, KS, MO, MS and TN, 86 have affirmative CMS emergency
status. There are 56 distinct CCNs and 984 distinct plan-county pairs.
Excluding repeated CCNs, mixed roles and nonblank suites leaves 31
records and 541 plan-county pairs. These counts measure site evidence
only.

Require an accepting clinician at the same location, matching registry
emergency taxonomy, a single consistent DAC emergency practice and an
exact normalized business name. Do not infer the clinician's billing
identity from the hospital. All same-NPI and same-EIN unmodified
professional overlaps compete across labels, including ambiguous POS
and multiple-price groups. Require a single positive negotiated amount
in exact cents, outpatient FFS, literal POS 23 and a matching state label.

One Missouri term survived for 99283 under provider group 2383 and rate
group 17654 in the [retained disclosure](https://www.centene.com/content/dam/centene/Centene%20Corporate/json/DOCUMENT/2026-12-03_centene-management-company-llc_ambetter-mo_in-network.json).
The filename date is December 3 and the reported update is December 7.
The group carries Exchange MO, Exchange Solutions and Exchange Solutions
Marathon. Modified rows remain separate. The expiration is a year 9999
sentinel. The site has blank suites, and the registry includes multiple
taxonomies. Verify the underlying billing and location evidence before
any use. The 17 existing Missouri plan-county pairs are product-level
opportunities only. The Mississippi site has a conflicting suite and no
unopposed term. No hospital facility price, complete episode, individual
cost, 2027 payment guarantee or integrated price is claimed.

## Missouri site ambiguity

The targeted DAC subset lists a second location for the Missouri
clinician with the same town, ZIP, business and specialty. Its street
and suite differ. The preferred roster also has two accepting addresses
for the same plan set, both with blank suites. The other roster street
differs from the hospital street. Whether it equals the second DAC street
was not tested. Only the exact hospital street links to the CMS
emergency evidence. Do not move services between the two locations or
assume the billing terms alone establish the place of delivery.

## Georgia and Kentucky pilot

Run `python -m scripts.discovery_centene_ga_ky_ed` for the prior
individual directory subset of 3,949 addresses. The 2027 preferred
records and targeted DAC are limited by earlier office selection. This
is not a population estimate. The replay processes local data only and
does not re-evaluate prices.

Among registry records listing emergency taxonomy 207P00000X, six
addresses matched a CMS emergency-capable hospital street. In Georgia
the Polk and DeKalb sites landed outside the targeted Floyd and Rockdale
counties. In Kentucky the Knox and Marshall sites fell outside Whitley
and Calloway. A Boyd County site had two records. One lacked matching
DAC emergency specialty. The other matched exact street, city, ZIP,
billing organization evidence in DAC, emergency specialty and blank
suites. The December 11 preferred individual roster covers the 22
KYN001 plans. The registry county field is empty. CMS and the NPPES
hospital address crosswalk supply the site county independently.

Five hospital organization NPIs share the Boyd CCN and address.
The retained Kentucky roster covers individuals only. No hospital
participation follows from that individual record. A facility directory
record with exact address, hospital identity, year, tier and plan set
is needed before considering this site. No new price or availability
claim follows.
