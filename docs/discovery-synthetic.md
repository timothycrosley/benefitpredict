# Household schedules and prior office terms

December 25, 2026. Private discovery evidence. Keep prior service terms, plan catalog evidence and household rates in separate measures.

## Schedule replay

Run from the discovery worktree with Python 3.14. Use the [CMS source](https://downloads.cms.gov/files/2026-10-20-synthesis.zip) already retained under raw/national-discovery on the verified volume. Preserve the indexed DC evidence dc-public.json from the vt-dc-id-ri-v1-g3f2renk handoff in the ignored destination before the second step.

```sh
python -B -m scripts.discovery_synthetic /mnt/benefitpredict/raw/national-discovery/2026-10-20-synthesis.zip "$BP_REFERENCE_BUILD/parity20/filings-2027.csv" build/discovery-synthetic
python -B -m scripts.discovery_households build/discovery-synthetic "$BP_REFERENCE_BUILD/parity20/filings-2027.csv" build/discovery-synthetic/evidence.json
```

* Vermont has 26 distinct eight-price vectors across 14 counties. Match all eight household amounts together and keep the named tiers. Exclude MVP Secure 77566VT0040013 pending current individual evidence. See [Vermont 2027 summaries](https://info.healthconnect.vermont.gov/compare-plans/qualified-health-plans/summaries-benefits-and-coverage/2027-sbcs).
* Rhode Island has 357 stale age cells on seven plans. See [Rhode Island evidence](discovery-rhode.md).
* DC has 13 CareFirst title matches and 11 Kaiser rounded endpoint comparisons. Hold the HSA wording conflict on 0007. Only 94506DC0390016 has all 51 amounts matching after expanding the 36 indexed [Silver table](https://www.dchealthlink.com/sites/default/files/v2/pdf/2027_LCSPPC_Listing.pdf) values. Direct retrieval returned 403. Require independent verification.
* Idaho has 561 plan-county matches at age 40 across 20 plans. Extrapolated prices differ from CMS in 8,807 of 28,611 cells by amounts ranging from minus two to plus four cents. See [Idaho evidence](discovery-idaho.md).

## Service terms

Coordinate reads before running `python -B -m scripts.discovery_office IDCN IPPO` and separately `python -B -m scripts.discovery_office MVP`. Reuse office-terms-sf4b48ea and office-terms-uxxqwdly when available. Replay `python -B -m scripts.discovery_office_review <id_folder> <vt_folder> "$BP_REFERENCE_BUILD/pricecheck19/sources.csv" build` with those directories. See vt-id-offices-v1-x90pyqmw for checksums.

Among 35 unchanged HIOS IDs, nine Regence designs have 172 historical plan-county leads. There are 351 county, role and code combinations with at least three named billers and 96 plan-county leads with a singleton. All 2,219 retained terms expire December 31, 2026. Limit the separate MVP pilot to 77566VT0040001. Its previously identified 12 negotiated and 13 fee schedule counties have predominantly unnamed billing entities. No extension to sibling plans or current service dates is supported.
