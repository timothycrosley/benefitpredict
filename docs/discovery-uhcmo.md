# Missouri UHC hospital billing and county review

Reviewed December 25, 2026. After SSD verification, run
`python -B -m scripts.discovery_uhcmo` with the retained inputs and
`python -B -m unittest tests.test_discovery_uhcmo`. Keep the generated
report and source captures in ignored `build/discovery-uhcmo`. The
private report is keyed by NPI and the disclosure's provider group ID.
The plan list and county FIPS describe the inventory at review time.

All 17 plans have the Missouri index product route.
Of 115 counties, 102 have no current basket services. Existing admission
evidence spans 15 counties, with only DRG 768 outside the basket in
Gasconade and Madison. Prior facility evidence is limited to matched sites.
It cannot establish absence from the full directory.

The first 2,113,703 uncompressed bytes of the December 1 disclosure include
all provider references. They agree with all 60,854 normalized rows. Of 18
prior hospital NPIs, nine have multiple business names and nine have a
single differing name. Treat these as unresolved billing identities.
For example, the Lake Regional NPI is attached to UP2U TELECARE in group
804. The disagreement originates in the disclosure. A conflict alone
does not prove the hospital is out of network.

## Livingston County lead

[CMS NPI Registry](https://npiregistry.cms.hhs.gov/api/?version=2.1&number=1912948308)
names Hedrick Medical Center as the DBA for Saint Lukes Hospital of
Chillicothe. NPPES omits the terminal street suffix. The
[hospital location page](https://www.saintlukeskc.org/locations/hedrick-medical-center)
and CMS hospital listing 261321 give the complete street at 2799 North
Washington Street, city, ZIP and matching phone. CMS supplies Livingston
County, FIPS 29117. The [hospital disclosure index](https://www.saintlukeskc.org/cms-hpt.txt)
independently ties the facility to the EIN in group 1399. Keep the group
and NPI together, since other NPIs sharing the EIN have different labels.

The retained admission extract links 13 negotiated inpatient institutional
MS-DRGs to this singleton group. Two are in the basket, 788 and 807.
The far-future expiration is a source field, with no guarantee of 2027
payment. The index route is inferred at product level. Hold all 17 pairs
until plan-specific participation and billing terms are verified.
Mercy Carthage in Jasper County is a separate provider lead in an
already represented county. The Springfield exact-name NPI has ambulance
taxonomy and is excluded. No prices were imported.

## Independent hospital identities

Run `python -B -m scripts.discovery_uhcmo_identity` against the pinned
review and private December 25 inputs. The second review covers 26
hospital NPIs, including the original 18. It checks NPPES legal names
and DBA records, CMS hospital CCNs and street, city, ZIP, phone, and
published EIN filenames for matching facilities. Nine records satisfy
those independent checks with no additional NPPES practice location.
Eight belong to the prior 18 and the ninth is Mercy Carthage.
The nine include Mercy Hospital South, whose rate group contains more
than one NPI. These checks establish no new prices or participation.
Use the NPI to join identity.json to review.json and then examine every
group, billing name and rate exclusion. Never use a corroborated EIN to
assign prices to another provider, location or plan.

The [Mercy index](https://www.mercy.net/cms-hpt.txt) gives Mercy Hospital
Washington a different EIN from Mercy McAuley Clinic. The insurer's EIN
matches the clinic, even though its filename includes the word Washington.
The [Scotland index](https://scmohospital.net/cms-hpt.txt) needs the MRF
HEAD response to see its filename. The [Hermann](https://www.hadh.org/cms-hpt.txt)
and [Madison](https://madisonmedicalcenter.net/cms-hpt.txt) links did
not provide a usable EIN. The Lake Regional and University Health Kansas
City indexes returned HTTP 403. St Louis Children's Hospital has a
second practice address in Chesterfield. The [BJC index](https://www.bjc.org/cms-hpt.txt)
confirms the EIN but cannot disambiguate sites. Likewise, the
[MU Health Care index](https://www.muhealth.org/cms-hpt.txt) links several
locations to one file. The Columbia NPI has three TINs in this disclosure.

The script records discrepancies in the CMS and registry addresses.
The [Pershing contact page](https://phsmo.org/contact) uses Avenue where
NPPES gives Street. [Mercy Jefferson](https://www.mercy.net/practice/mercy-hospital-jefferson/)
shows Festus and CMS lists Crystal City. The [Salem hospital](https://www.smdh.net/)
and NPPES agree on the physical address, while CMS gives a PO box. These
remain unresolved for strict site matching. Hedrick's missing suffix is
also held under the strict address comparison and documented separately
above. No hospital charge file was downloaded in this review.

## Subsequent service check

The [Kansas and Missouri service review](discovery-uhcks.md) found
explicit 2025 reports of no inpatient labor or delivery at Hedrick,
Mercy Carthage and Wright. Hold the delivery terms above even where
hospital identity is corroborated. Neither enrollment nor an insurer
fee schedule demonstrates availability of these services.
