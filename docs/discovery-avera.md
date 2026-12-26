# South Dakota Avera and Pennsylvania Together Blue checks

Reviewed December 25, 2026. Both checks are offline and add zero prices. Run
after the project SSD checks with the retained private inputs available.

```sh
python -B -m scripts.discovery_avera
python -B -m scripts.discovery_together
python -B -m unittest tests.test_discovery_avera
```

## South Dakota

The [issuer roster](https://www.ahsecure.net/CMS/plans-1.json) matches all
30 base 2027 CMS individual plans by HIOS ID and marketing name. The 740
plan and county keys agree with the reviewed inventory. ConnectPlus EPO
SDN001 repeats ten names across SDS001 and SDS003, with 50 and 16 counties.
DirectConnect HMO SDN002 uses SDS002 with eight counties.

The December 1 [transparency index](https://portaldocs.avera.org/machinereadablefiles/InNetwork/2026-12-01_Avera-Health-Plans_index.json)
uses EIN identifiers. Structures 0 and 4 contain individual on-exchange
sponsors. The retained files have matching names under a path omitting
the extra Avera segment. The DirectConnect filename says off exchange
even though the structure also contains on-exchange sponsors. Treat both
links as inferred. Of 320 unrouted keys, 145 of 290 ConnectPlus and 15 of
30 DirectConnect have matching sponsor text and rating areas. The rest
have only family evidence. These counts depend on the live read-only
inventory at review time.

ConnectPlus has 53,652 negotiated CPT and HCPCS entries expiring April 30,
2027. DirectConnect has 38,119 expiring December 31, 2026. Both report
mixed billing class and setting. Respectively 53,408 and 37,860 use
CSTM-00, with multiple service locations on the rest. Neither schedule
establishes isolated clinician or facility billing. MS-DRG entries are
percentage based. No provider directory participation was verified.

## Western Pennsylvania

[Highmark's 2027 announcement](https://www.highmark.com/newsroom/press-releases/highmark-announces-2027-affordable-care-act-products-in-western-pennsylvania)
adds Beaver to Allegheny, Butler, Erie, Washington and Westmoreland for
Together Blue with AHN EPO. The pinned Highmark review has 16 related
plans across 33709PA163 through 165, PAS005 and PAN006. The announcement
supports family geography only. It does not enumerate each plan or
explicitly distinguish the two Virtual Choice and one Major Events plans.

The [Heritage Valley list](https://www.heritagevalley.org/patient-visitor-resources/pricing-transparency/)
links Beaver and Sewickley files. Only bytes 0 through 65535 were inspected
per file. Both headers show March 27, 2026 despite December modification
dates. Neither sample shows Together Blue. Other Highmark product names
and AHN affiliation cannot establish contracted rates. Remaining rows
were not examined. Keep the private samples under ignored build paths.

The pinned reports are build/discovery-avera/review.json and
build/discovery-avera/together.json. Join Avera plans by HIOS ID and
county FIPS. Keep Together Blue family counties separate from plan IDs.
