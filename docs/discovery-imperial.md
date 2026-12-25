# Imperial Insurance Companies, Texas individual HMO, 2027

Private research, December 25, 2026. Existing catalog of eight base IDs and
104 complete county pairs verified. No new prices, listings or pricing routes.
The carrier and CMS agree on all 36 designs, including eight off-exchange
variants. Exclude three small-group plans also present in the carrier file.
Standard exchange designs include a catastrophic plan with separate eligibility.

The [carrier Texas page](https://imperialhealthplan.com/individual-and-family/texas/)
lists 2027 schedule and SBC links by design. Page 9 of the linked
[Classic contract](https://documents.imperialhealthplan.com/www/individual-and-family/CY-2027/texas/IIC-HMO-SMB-EOC-2027-TX%2006092026%20v3.pdf)
agrees with all 13 CMS service area counties for Classic plans, with residence,
living or work in the service area and limited exceptions. All Preferred designs
still link a 2026 contract. The older SBC policy URL redirects to the general
individual page. Hold any extension of the Classic contract to Preferred.

## Directory evidence

The [issuer index](https://info.caremark.com/content/dam/enterprise/hearthaus/json/Imperial%20Index%202027%20TX.json)
links a [plan file](https://info.caremark.com/content/dam/enterprise/hearthaus/json/Imperial%20TX%202027_Plans%20File_09092026_1024.json)
dated November 19 and a [provider file](https://info.caremark.com/content/dam/enterprise/hearthaus/json/providerjson_TX.json)
with November 10 records. All 22,866 records show exactly the same eight 2027
individual IDs. All mark the three Classic IDs STANDARD, despite the plan file
marking every ID PREFERRED. The other five IDs agree as PREFERRED. Do not use
a tier label as a negotiated amount or assume shared fee schedules across
these designs. The CMS network name is Imperial Value, ID TXN001.

The cached file includes 21,318 individual and 1,548 facility records. Exact
NPI, kind, TX ZIP and city matches to the December registry in unambiguous
service-area counties give 8,806 clinician NPIs, 8,625 listed as accepting, and
969 facility NPIs across 11 counties. Hays and Comal have no strict matches.
This is a registry corroboration limit. It cannot establish absence of providers.
The broad clinical taxonomy indicator includes subspecialties and does not
show assigned PCP eligibility. The team's hospital address result independently
matches 20 facility NPIs in seven counties by NPI, ZIP, city and county. Eight
more NPIs have only the hospital crosswalk county and remain separate. The
roster is shared across designs. Never sum provider counts over plans.

The [TiC page](https://imperialhealthplan.com/individual-and-family/transparency-in-coverage/)
did not link a medical in-network schedule in its inspected HTML. The
[interoperability page](https://imperialhealthplan.com/individual-and-family/interoperability/)
lists four FHIR resources. The endpoints remain unqueried. Neither supplies
plan-specific price evidence.

## Reproduction

Run `python -B -m unittest tests.test_discovery_imperial` and, with the retained
references and carrier inputs saved by their keys under the ignored output
directory, `python -B -m scripts.discovery_imperial > build/discovery-imperial/audit.json`.
Python 3.14, DuckDB, ijson and pdftotext are required. The importer checks
document dates, design IDs, on/off status, all directory tiers and local hashes,
then runs a single-thread aggregate query. No provider identifiers or patient
data enter the report. Sources list exact URLs and hashes. Carrier files were
retrieved December 25. The retained manifest and directory are from December
20. The hospital join is from December 25, with a December 23 plan baseline.
Rows are keyed by base HIOS in `plans`, full HIOS with suffix in `designs`,
base HIOS and FIPS in `offerings`, and FIPS in `counties`.
