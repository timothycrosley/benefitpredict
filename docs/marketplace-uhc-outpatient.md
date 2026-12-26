# UHC exchange setting review

On December 25, 2026 the December exchange inventory contained 70
NETWORKEXGN sources. Reviewing all 81,719,200 negotiated price objects
in 704,625,540 compressed bytes took 165.834 seconds on one worker. Each
was institutional and inpatient. This includes 9,712,234 Texas medical,
66,356 ancillary and three Amwell prices. Never infer setting from the
code or the service name. The three sources are separate in the
[Texas medical index](https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/2026-12-01/2026-12-01_UnitedHealthcare-of-Texas-Inc_index.json).
Candidate routes involved 425 plans. Only 374 were in the offering
inventory, representing 17,649 plan-counties across 23 states. These are
investigation leads. No new verified outpatient links were created.

[UHC's 2027 navigator information](https://www.uhc.com/individuals-families/aca-marketplace/aca-plan-navigators-assisters)
describes a separate Sanitas primary care arrangement. The Florida
candidate keeps all eight Sanitas plans in Broward, Miami-Dade and Palm
Beach separate from FLN011, despite facility overlap. The 12 Arizona
Sanitas plans in Maricopa have a different issuer from the broad network.
The Illinois list agrees with the 31 candidate counties for 16 plans.
Do not interpret cross-border provider access as plan availability.
The two removed Illinois hospitals had no matching registry hospital
names among the UHC Illinois medical disclosure's provider NPIs.

## Alternative hospital evidence

Inspected [Texas Health](https://www.texashealth.org/cms-hpt.txt),
[Baylor Scott & White](https://www.bswhealth.com/cms-hpt.txt),
[Houston Methodist](https://www.houstonmethodist.org/cms-hpt.txt) and
[Memorial Hermann](https://memorialhermann.org/cms-hpt.txt) indexes.
The four lists provided 92 links. A single 256 KiB prefix per list gave
three readable CSV headers and one unresolved format. A prefix cannot
establish absence. Memorial Hermann Cypress distinguishes UHC Exchange
and Kelsey-Seybold Exchange. The separate Memorial City disclosure was
retrieved in full from the same index and verified independently.

The April 1 Memorial City disclosure lists NPI 1740233782 and 921 Gessner.
The [hospital site](https://memorialhermann.org/locations/memorial-city)
and the NPPES practice address agree on 921 Gessner Rd, Houston TX 77024.
The suffix differs from the disclosure. Keep the existing CMS address
crosswalk unchanged and avoid attributing this record to another NPI
at that location. UHC Exchange has 114 outpatient algorithm rows and
no corresponding negotiated dollar amounts. The 540 unambiguous
unmodified outpatient basket fee schedule entries for Aetna Exchange
and two Community Health products retain the hospital's APC annotation.
They are facility-only research records. No plan ID, network, facility
participation, standalone service price or patient cost is inferred.

## Reproduction

Use the project environment with PYTHONPATH=src on the verified SSD host.
The commands retain only counts and provenance in the setting audit,
attempts and candidate labels in the hospital probes, and the public
hospital CSV under private raw storage. The last command checks its
pinned digest and writes a research-only schedule and evidence report.
HPT_LOG denotes the reviewed attempts.json, whose digest is pinned.
Review a refreshed index before changing this pin.

```sh
python -m scripts.marketplace_uhc_outpatient "$INVENTORY"
python -m scripts.marketplace_uhc_hpt
python -m scripts.marketplace_uhc_memorial "$HPT_LOG"
python -m scripts.marketplace_uhc_memorial_verify
```

## Separate Illinois practice review

The [CMS notice](https://www.cms.gov/files/document/illinois-west-suburban-medical-center-9-15-2026-pdf.pdf)
terminates the Medicare hospital agreement at 3 Erie Court as of
September 30, 2026. The [Village of Oak Park](https://www.oak-park.us/News-articles/Statement-Regarding-West-Suburban-Medical-Center)
also reported the disruption. A similarly named practice in the Blue
Choice Preferred PPO candidate requires separate review. Run
`python -m scripts.marketplace_uhc_il_closure` using the retained December
NPPES and normalized Blue Choice rates. This checks professional rate
groups against the registered addresses of role-compatible clinicians
in Cook County. It cannot establish where a service was performed.

Of 627 professional amounts, 281 included a potential match at the
address in the notice and elsewhere. Another 204 matched only other
addresses. No amount matched only the noticed address. Hold 142 without
a role-compatible clinician in the same amount and group from this
screen. Do not infer appointment availability or commercial participation
from Medicare status. Keep these data out of UHC coverage counts.
