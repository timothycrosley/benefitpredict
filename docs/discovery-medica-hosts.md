# Medica host review, December 25

This retained evidence review covers US individual market disclosures.
No new requests were made. A missing status cannot establish permission or
a successful fetch.

| Host and path | Retained result |
| --- | --- |
| www.medica.com/transparency-in-coverage | HTTP 403, recorded during the Nebraska Elevate review |
| www.medica.com/member-forms/individual/2027-plan-documents/engage-by-medica | HTTP 403, 2027 Minnesota Engage |
| portal.medica.com/visitor/sbcsearch/docdisplay | HTTP 403, 2027 Minnesota sample 31616MN0420031-00 |
| medica.healthsparq.com/healthsparq/public/ | Prior review for Elevate 20305NE003 recorded insufficient matching evidence. No HTTP status or access restriction recorded there. |
| mrf.healthsparq.com/medica-egress.nophi.kyruushsq.com/prd/mrf/MEDICA_I/MEDICA/ | March 1, 2026 Health Plans, Insurance Company and Community Health Plan indexes returned HTTP 206. In-network probes returned 62 HTTP 200 results and 48 rate ranges returned HTTP 206. |
| mrf.healthsparq.com/medicahealthplans-egress.nophi.kyruushsq.com/prd/mrf/MEDICAHEALTHPLANS_I/DEAN/ | December 1, 2026 Dean index HTTP 206, separate issuer |
| deancare.healthsparq.com/healthsparq/public/ | Legacy HTTP 200, separate portal |

The primary team's `marketplace_elevate.py` attempts list and
`marketplace_minnesota_blue.py` failures supplement the SQLite attempts
table. The latter table alone misses the Medica portal review. The vendor
names containing kyruushsq.com above are URL path segments. No direct
Kyruus host restriction follows from these entries. The March metadata
links [dated medical evidence](discovery-direct-bindings.md#medica-medical-and-vendor-routes).
No later Medica pricing was established.
