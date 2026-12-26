# Ambetter Kentucky participation and professional prices

The [2027 issuer plans](https://api.centene.com/ambetter/reference/plans.json),
[Kentucky exchange materials](https://www.ambetterhealth.com/en/ky/2027-brochures/),
[approved submission](https://insurance.ky.gov/ppc/Ratefil/pdf/2026-010890-R.pdf)
and retained preliminary RBIS plan records identify 22 designs across
108 full counties. The [December 3 medical index](https://www.centene.com/content/dam/centene/Centene%20Corporate/json/DOCUMENT/2026-12-03_ambetter_index.json)
uses ten-character HIOS products. All 22 marketing names match one
product and title entry after removing the issuer's state prefix. The
two asthma/COPD filing titles omit the dollar sign before zero. The
issuer feed and index preserve it. The shared December 2 file contains
only Exchange KY provider labels.

Keep plan availability preliminary and price links inferred. Neither the
2027 preferred tier nor titles alone establish plan-specific amounts.
Do not add these records to verified direct offers, public releases,
patient estimates or confirmed network availability.

| Scope | Screened offerings | Corroborated | Distinct plan–county–codes | 3+ practices in a role | With 99213 |
|---|---:|---:|---:|---:|---:|
| 16 continuing plans | 1,024 | 800 | 7,024 | 3,040 | 784 |
| 6 new plans | 384 | 300 | 2,634 | 1,140 | 294 |

All 16,656 local compact clinician listings were found in 64 retained
[issuer directory files](https://api.centene.com/ambetter/reference/cms-data-index.json).
Require the same individual, street, city, ZIP and date, and the preferred
tier for every exact 2027 plan. Require single unmodified negotiated
professional fee-for-service terms with explicit outpatient setting and
compatible POS, billing EIN, exact NPI, specialty, county, city, ZIP,
screened practice and local amount. Parse the issuer's month/day/year
expiration field. The independent amount, practice and directory checks
found no unmatched rows among 52,096 selected records, covering 813
individuals, 819 county-practice pairs, 34 services and 50 counties.
Some listings were marked as closed to new patients.

## Reproduction

Run from the project Python environment on the verified SSD. Use the
retained parity20 manifest, continuity folder, Kentucky URR filings.json
and the first command's directory. The evidence files pin the inputs.
Only the final command builds a cross-state directory. It keeps distinct
preferred plan sets by location state and joins addresses to memberships
through plan_set. It does not require all plans to share a directory.

```sh
export PYTHONPATH=src
python -m scripts.marketplace_ambetter_ky_directory "$MANIFEST"
python -m scripts.marketplace_ambetter_ky "$CONTINUITY" "$FILINGS" "$DIRECTORY"
python -m scripts.marketplace_ambetter_ky_shared "$MANIFEST" "$DIRECTORY/evidence.json"
```

## Cross-state checks

The regional review extends the directory scan above to individual
plan memberships. It requires exact NPI, city and ZIP5 against the
registry plus county, taxonomy, role, explicit group network label,
typed EIN and source amount checks. Street precision is unavailable
for this join. A practice ID ranks distinct normalized EINs within
county and source panel. The private package drops the ID. Never join
IDs across panels or infer individual address precision. December
disclosures and a year-9999 expiration establish a snapshot only.

| Regional scope | Plans | Screened offerings | Supported offerings | Plan–county–codes |
| --- | ---: | ---: | ---: | ---: |
| PA, NJ, NV | 27 | 639 | 375 | 4,267 |
| MI, AR, LA | 49 | 2,106 | 1,324 | 17,978 |
| OH, IN, TN, MO, MS, SC, AL, NC, NE, AZ, OK, FL and TX Premier | 305 | 17,428 | 10,646 | 136,893 |
| GA Premier | 26 | 3,874 | 1,820 | 26,182 |
| GA Wellstar, Plus and Candler SELECT | 9 | 42 | 36 | 684 |
| TX Value | 21 | 70 | 70 | 1,897 |

The first row uses preliminary full-county continuity evidence. Nevada
also requires singleton Exchange NV groups and products 45142NV001 and
45142NV003. Georgia Premier uses the inventory's inferred network.
The [Georgia manual](https://www.ambetterhealth.com/content/dam/centene/peachstate/ambetter/PDFs/2027-ga-provider-manual.pdf#page=16)
and [2027 issuer grid](https://www.ambetterhealth.com/content/dam/centene/Centene%20Corporate/web-files/Grid/2027-AMB-Grid-Brochure-V3.csv)
support separating each SELECT product. The Candler mapping retains
the disclosure spelling Chandler. Hold 70893GA0030076 for its title
conflict. All price associations remain private product-level evidence.

Run one network at a time from the same environment as above. The
state reader reuses verified archived raw sources and checks that all
provider references resolve. Use each resulting review folder in
the private builder. Each package requires its pinned predecessor.
The append operation rejects overlapping plan IDs or networks and
checks the inventory in read-only mode. The proof files carry checksums
and the exact private review paths.

```sh
python -m scripts.marketplace_ambetter_ky_expand "$PANEL" "$SHARED" "$CONTINUITY/opportunities.csv"
python -m scripts.marketplace_regional_product "$BASE" "$INVENTORY" "$PA" "$NJ" "$NV" "$MI" "$AR" "$LA"
python -m scripts.marketplace_regional_product --append "$SIX" "$INVENTORY" "$OH" "$IN" "$TN" "$MO" "$MS" "$SC" "$AL" "$NC" "$NE" "$AZ" "$OK" "$FL" "$TX"
python -m scripts.marketplace_regional_product --append "$NINETEEN" "$INVENTORY" "$GA_PLUS" "$GA_WELLSTAR" "$GA_CANDLER" "$GA_PREMIER" "$TX_VALUE"
```

### Iowa and Kansas

The [2027 issuer comparison](https://www.ambetterhealth.com/en/health-plans/)
lists Premier and Solutions in both states. Each disclosure has exactly
two group labels. Require both on the same reference under the same
rate. Iowa uses Exchange Core National and Exchange Solutions. Kansas
uses Exchange KA and Exchange Solutions. No alias or singleton assignment
is needed. Retain individual directory membership for the exact 2027 plan
and reject conflicting amounts for the same practice, role, code and POS.

| State | Screened offerings | Supported offerings | Plan–county–codes |
| --- | ---: | ---: | ---: |
| IA | 1,241 | 799 | 6,613 |
| KS | 1,547 | 799 | 7,599 |

Use panels IA and KS in the expansion command, then append both review
folders to the package with Georgia and Texas Value. These 26 regional
Ambetter panels total 471 plans, 15,869 supported offerings out of 26,947,
202,113 distinct services and 1,783,258 product-level price links.
Kentucky is tracked separately.

### Secondary practice locations

After the Virginia addition, the December NPPES secondary practice
location file supplied 68 more supported offerings in four states.
Match the exact NPI, street, suite, city, state and ZIP5 on the issuer
directory address and registry secondary site. Require unique ZIP
county, active clinician identity, compatible taxonomy, preferred
2027 plan, exact billing EIN, explicit network group and the same
negotiated amount in the local practice screen. Keep the address
private. These checks show corroboration for the product and county.
They cannot guarantee that the service is performed at that location.

| State | New offerings | New services |
| --- | ---: | ---: |
| AR | 15 | 105 |
| LA | 19 | 38 |
| MO | 17 | 51 |
| TX | 17 | 85 |

The cumulative regional Ambetter scope then reached 15,937 supported
offerings, 202,392 services and 1,783,537 price links. Each additional
offering had no prior price in that participation package. Inventory
gains require comparison against the national union.

```sh
python -m scripts.marketplace_ambetter_ky_secondary
python -m scripts.marketplace_regional_product --append "$AFTER_VA" "$INVENTORY" "$AR_SITES" "$LA_SITES" "$MO_SITES" "$TX_SITES"
```

### Illinois

Use panel IL with the retained Illinois issuer and state review. Its
597 corroborated full-county listings span 25 exact plan IDs and
two HIOS products. The 15 distinct product and marketing-title
combinations in the disclosure index include repeated designs across
Cook and non-Cook offerings. Require the exact ID, accepted service
area, county and preferred membership, even when names coincide.
All 1,463 provider groups carry only Exchange IL.

The December 11 directory matched December 2 professional terms for
350 offerings and 3,089 distinct services. The 30,215 witnesses include
966 distinct clinician NPIs. Treat the network as inferred under
27833:ILN001:2027. The combined Illinois package also includes the
two separately reviewed [Oscar products](marketplace-oscar-tx.md).

### Additional clinician addresses

The [CMS Doctors and Clinicians file](https://data.cms.gov/provider-data/dataset/mj5m-pzi6)
can independently corroborate clinician addresses. Only the issuer
directory establishes network membership for this check. Retain exact
NPI, street, suite, city, state and ZIP5 with an unambiguous county.
Exclude suppressed secondary address lines. Require the same typed
billing, medical group label, taxonomy, amount and role checks used
for the earlier site extension. Each proof includes all prior network
rows and any new offerings are disjoint by plan and county.

| State | Additional offerings | Additional services |
| --- | ---: | ---: |
| AR | 15 | 45 |
| AL | 19 | 57 |
| TN | 19 | 76 |
| OK | 21 | 21 |
| KS | 17 | 68 |
| IL | 13 | 39 |

These 104 offerings add 306 services. Across all 30 regional reviews
including Virginia and Illinois Oscar, the private total is 524 plans,
16,623 offerings, 208,249 distinct services and 1,820,923 screened
product-level price links. These are package counts before deduplication
against other sources.

```sh
python -m scripts.marketplace_ambetter_ky_dac
python -m scripts.marketplace_regional_product --append "$AFTER_IL" "$INVENTORY" "$AR_DAC" "$AL_DAC" "$TN_DAC" "$OK_DAC" "$KS_DAC" "$IL_DAC"
```
