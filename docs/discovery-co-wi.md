# Colorado 66699 and Wisconsin 38166 medical routes

Reviewed December 25, 2026. The snapshot combines `build/market-links.json` with read-only SQLite metadata from `/mnt/benefitpredict/staging/national-coverage/review-szr868bk/inventory.sqlite` and indexed issuer pages. No price or provider files were opened or downloaded. Digests below are recorded metadata. The snapshot predates any subsequent normalization or integration work.

## Colorado

The [Denver Health Medical Plan shared index](https://dhmp-transparency-in-coverage.s3.us-west-2.amazonaws.com/2026-12-07_DHMP-hios-shared_index.json) has digest `3ab273b78d5a945d36508cff2843153255033068ecf5403551abf1c14fea55db`. December 7, 2026 is in the filename. The market report records no internal update date or schema version. Eight of 13 individual occurrences match the basket, spanning 96 unpriced plan–county listings. All eight reference the same three URLs.

| Product | Full base IDs or suffixes within the specified product | Listings |
| --- | --- | ---: |
| Elevate Health Plans | 66699CO0030008 and 66699CO0070001, 0002, 0003 | 32 |
| Peak | 66699CO0150001 and 66699CO0160001, 0002, 0003 | 64 |

The [shared fee-for-service route](https://www.denverhealthmedicalplan.org/transparency-coverage/files/2026-12-07_DHMP_in-network-ffs-hios-shared.json) has SHA-256 `e98f81d28b4b3e46b812517cd284b6a9ff614735f5f166156f4fc4ba3e51bcfc`, 49,121 response bytes and 3,874 compressed bytes. The review table records a price and an encoded NPI list warning. Inspect encoding, group membership, billing entity and competing terms before using this route. Capitation and bundle links point to identical 160-byte content, digest prefix `f2ecb89703`, flagged as missing the in-network array. Count that content only once. The directory table had no issuer-specific 2027 leads.

[Denver Health's exchange network page](https://www.denverhealthmedicalplan.org/exchange-co-option-brokers-features-benefits) and [member directory choices](https://www.denverhealthmedicalplan.org/become-member/elevate-exchange) distinguish Denver Metro and Northern Colorado from Peak Mountain and Southwest. Denver Health Medical Center and Denver Health Winter Park Clinic appear in both network descriptions. The first also names Banner Health in Larimer, Weld and Morgan counties. Peak lists examples including Middle Park Health, Pagosa Springs Medical Center and Durango Surgery Center. Treat these as targeted site-verification leads. Network descriptions alone do not establish billing identity, provider specialty, a unique contracted fee or local plan availability. The shared index cannot substitute for the separate provider lists.

## Wisconsin

The [Security Health Plan index](https://shp-web-public.s3.amazonaws.com/PRD/table-of-contents/2026-12-01_SECURITY-HEALTH-PLAN_index.zip) has digest `f7b3741e9ac22c31367312722fdede0c986f1eea0c68d681f270e9d15da9d570`, version 2.0.0, dated December 1, 2026. The 999 group and 69 individual occurrences include 12 exact individual basket matches. Each network has six exact IDs across 13 counties. Select has 48 unpriced listings among its 78 and SimplyOne has 54 among its 78. Both products have two more current IDs ending 0031 and 0032. Their 52 listings lack an exact index match. Retain the product-peer evidence separately. Overall, 154 of 208 listings had zero current services in this snapshot.

| Network | Exact IDs by product prefix and four-digit suffix | Retained file | Recorded SHA-256 |
| --- | --- | --- | --- |
| SHP Select | 38166WI018 with 0014, 0023, 0026, 0027, 0028, 0030 | in-network_PRG000207_4012810_C0004279648.zip | `104e9a755f31f60071359718d8154a2a1fead821be824c347ceaca50ff95982e` |
| SHP Select | Same six IDs | networx_PRG000207_4012810_231-1160.zip | `1a5f82beac8b04d764e654e8c2a438fc47b0c6a950dcccea91970caee1103850` |
| SHP SimplyOne IFP | 38166WI027 with 0001, 0007, 0011, 0012, 0013, 0030 | in-network_PRG000240.zip | `0c7c13b2784ce5bdcece88f6ecb7d8fefe8df5fde29269d5010bfaa6ed69f9a3` |
| SHP SimplyOne IFP | Same six IDs | networx_PRG000240.zip | `84fb13265ab291cd0749dfea94ebfa4d88c39f20fb6f827e36e76e2a0963f40a` |

The review flags prices in all four ZIPs. The two routes per network need competing-price checks and do not double the number of listings. Neither the review flag nor a product-peer link verifies medical service scope. Both networks reference Northwood. [Security's affiliation guidance](https://www.securityhealth.org/providers/join-the-security-network) assigns durable medical equipment affiliation to Northwood. The shared route returned 403 in retained attempts. Do not retry it or treat it as a general medical schedule.

The [2027 Select brochure](https://www.securityhealth.org/-/media/Individual-and-Family/2027-IFP/2027-Select-Sales-Brochure.pdf#page=1) and [SimplyOne brochure](https://www.securityhealth.org/-/media/Individual-and-Family/2027-IFP/2027-SimplyOne-Sales-Brochure.pdf#page=1) both name Sanford Health–Marshfield Clinic. Select additionally names Essentia, Tamarack and only selected Oakleaf providers. The SimplyOne summary distinguishes network care, authorized exceptions and emergency coverage. Do not transfer participation, provider-level amounts or specialty roles from one network to the other.

The retained [Security provider directory](https://shp-web-public.s3.amazonaws.com/PRD/exchange/providers.json), SHA-256 `499fe591f94944fa276c168df797aaaa1cbeb56757744b71b875e9f2bcd39a6d`, had 467,069,682 bytes and 33,524 eligible records. Its 32 distinct 2027 plan leads exceed the 16 basket matches. The priority table recorded zero screened at review time. Before any coordinated targeted read, check subsequent work and retain exact plan, year, tier, location and billing evidence. No new service credit follows from this report.
