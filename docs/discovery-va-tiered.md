# Virginia 2027 Anthem Tiered PCP

Run `python -B -m scripts.discovery_va_tiered` offline with private retained inputs from the discovery worktree. Run `python -B -m unittest tests.test_discovery_va_tiered` to check rejection of wrong networks, exchange status, geographic scope and ZIP drift. The ignored output `build/discovery-va-consumer/tiered.json` contains every source path and SHA-256 digest plus the preliminary rows by plan and county. Original report SHA-256 is `3dcd5a902044b9de1deb7322fc76e6f2b749d2f3930a6e39c630b4574825a2aa`.

## Evidence chain

The [issuer VA roster](https://www22.elevancehealth.com/cms/PLANS_VA.json) dated December 12, 2026 links each 2027 HIOS ID to its contract code. On December 25 the two public document pages returned one English summary each for Virginia Individual HMO, On, new/renew, January through December 2027, Pathway X Tiered PCP & Hospital. The [search form](https://www.sbc.anthem.com/dps/search/datas) and [document download](https://www.sbc.anthem.com/dps/search/previewDocument) use the public page's POST controls. For manual replay use the linked pages below and select the English summary, then follow its page 1 contract link. The retained files use the code plus .html, .json, .pdf and -eoc.pdf respectively.

| HIOS | Public page | English SBC ID | Contract | Individual / family deductible | Individual / family limit |
|---|---|---|---|---|---|
| 88380VA0990054 | [Silver 0HAX](https://www.sbc.anthem.com/dps/ccd0HAX) | 166712061782 | [Silver EOC](https://eoc.anthem.com/eocdps/0HAXIND01012027) | $3,700 / $7,400 | $11,000 / $22,000 |
| 88380VA0990056 | [Gold 0J2W](https://www.sbc.anthem.com/dps/ccd0J2W) | 166712061787 | [Gold EOC](https://eoc.anthem.com/eocdps/0J2WIND01012027) | $1,250 / $3,750 | $8,150 / $16,300 |

Both summaries on page 2 distinguish $5 designated EPHC primary care visits from ordinary in-network visits at $40 Silver or $50 Gold. The deductible is waived for these visits. Specialist visits require referral and show 25% coinsurance after deductible. Verify participation and designation independently. No CSR, provider or negotiated-price inference.

## Map limitations

The [preliminary CMS archive](https://downloads.cms.gov/files/2026-10-20-synthesis.zip) assigns both plans to VAN002 and VAS004. The [state approval](https://www.scc.virginia.gov/media/sccvirginiagov-home/consumer-home/insurance/life--health/tips-guides--publications/ratedataandmap2027.pdf) lists ATEM-134903117 for all rating areas at issuer level. The [on-exchange issuer list](https://www.scc.virginia.gov/media/sccvirginiagov-home/consumer-home/insurance/life--health/tips-guides--publications/carrier-and-area-list-2027.pdf) pages 1–2 corroborates all 45 whole counties and 37 Fairfax County ZIPs per plan via retained issuer footprints. This is the exact subset of the broader VAN001 footprint in areas 7, 9 and 10 with 20, 15 and 11 counties respectively. The preliminary rate table has 51 age bands per plan in each of those three areas. Both area and rate records derive from CMS, so their agreement adds no independent geographic proof.

Each EOC page 1 identifies the on-exchange contract and describes issuer exclusions for the City of Fairfax, Town of Vienna and area east of State Route 123. Page 101 requires service-area residence. The 37 Fairfax County ZIPs cannot decide address eligibility. No independent 2027 product-specific service map was established. Hold all 92 rows as issuer-corroborated preliminary leads, including both partial rows. No verified premiums, sales or price additions.
