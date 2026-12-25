# 2027 pharmacy directory and drug file collisions

December 25, 2026. Run `python -B -m scripts.discovery_rx_overlap` in the discovery worktree. The script reads only directory metadata, current basket listing keys and explicit identity changes in the immutable local review database `/mnt/benefitpredict/staging/national-coverage/review-bzrm25or/inventory.sqlite`. The resulting private JSON includes recorded URLs, declared source digests, exact plan memberships by digest, and current direct and alias counts. The stored run is `build/discovery-va-consumer/rx-overlap.json`, SHA-256 `5fc9b10f48c48c77cb76d8fd1d101cb2b0e8ea942398d651cc3fceba3bc7da6a`. Rerun `python -B -m unittest tests.test_discovery_rx_overlap` for synthetic duplicate URL, content, year, product, kind, issuer and county tests.

No directory payload, issuer portal, clinical record or external link was accessed. Declared digests were not recomputed. The year comes from directory_lead. Counts represent metadata leads and current basket listings, with no evidence of drug coverage, pharmacy participation, current pricing or tier selection.

| Kind | States | State issuers | Distinct digests | Plan leads | Current matches | Current county listings |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| rx | 28 | 38 | 48 | 547 | 516 | 21,061 |
| pharmacies | 24 | 33 | 7 | 542 | 512 | 23,845 |

Drug files overlap for 72 plan leads and 68 current plans across 1,191 listings. The 542 pharmacy directory leads have one digest each. Six current pharmacy plans under NJ 37777 depend on 126 explicit county aliases. No current drug match needed an alias. These are within-kind counts and should never be added together.

## Decision rules

1. Match the full 14-character HIOS base ID with its state, issuer, year and kind. Keep the local plan and county for each alias. Require identity_change to match original plan, state and county, with issuer and target equal to the directory record, and current_basket.canonical_plan equal to that same target. A suffix match, carrier name or shared administrative site has no weight. No inference to CSR variants.
2. Deduplicate repeated identical digests only within the exact key, preserving every recorded file reference. Retain different digests even when URL and row counts agree. Keep adjacent years separate, particularly for both Wellmark states and NH.
3. If distinct digests share a plan, hold the alternatives. Require published variant-to-formulary evidence or a documented complete partition scheme before combining. Directory URL metadata cannot establish the tier configuration, page sequence, completeness or effective date. Keep absent current identifiers separate.
4. A kind=plan record is an independent metadata comparison. Its absence does not invalidate an exact basket listing. Its presence alone cannot establish an exchange offering.

## Collision details

Each seven-state ACNext-family pair covers nine identical 2027 plan IDs. The filenames explicitly label 4T and 6T and include September and both years. Their parent directory uses 2026. The 2027 records come from explicit year links. Selecting the larger file or appending both would be unsupported.

| State and issuer | Current overlapping plans | Current listings | 4T digest prefix | 6T digest prefix |
| --- | ---: | ---: | --- | --- |
| DE 72760 | 9 | 27 | 1ca3895d51 | a42d64ce5c |
| FL 67926 | 8 | 128 | 2504e67104 | 2902b0fd67 |
| IN 11003 | 9 | 63 | cf9476c3e2 | c231821df9 |
| LA 38246 | 8 | 200 | d25ea8006b | 5e8ebcab0a |
| NC 17414 | 8 | 368 | a52f399b9b | 03b50e0234 |
| OH 10337 | 9 | 99 | bf336bc093 | 254e3aa51f |
| SC 73107 | 8 | 216 | 346b99b00d | 5ecd835ef9 |

NC 17414NC0010012 occurs in both drug files but in neither the matching plan directory nor the current basket. The NC plan directory has four further IDs, 17414NC0010010, 17414NC0010015, 17414NC0010016 and 17414NC0010017, absent from both drug files and the current basket. The other eight match both drug files, the plan directory and current listings. FL 67926FL0010007, LA 38246LA0010007 and SC 73107SC0010007 are each drug-only and absent from the basket. The plan-only endings 0005, 0010, 0011 and 0012 in those three 001 products also have no current matches.

NH 59025 has four digests at the same recorded Harvard Pilgrim URL for nine plans and 90 listings. Records number 1,000, 1,000, 1,000 and 981, which could indicate pagination. No page order or completeness proof is present.

## Shared links with separate memberships

Wellmark's single recorded URL covers four distinct digests. The two IA 25896 files map to disjoint current sets under product 25896IA037. Digest c19ada876a covers endings 0002, 0003, 0005, 0006, 0010 and 0011 across 442 listings. Digest 6fa4e4afae covers endings 0012 through 0015 across 320. The two SD 50305 files cover six and eight plans respectively, 294 listings together. There is no corresponding 2027 kind=plan lead for either issuer. A separate CBG URL is shared across MT 32225 and UT 42261, again with disjoint identifiers.

## Declared digests for overlapping or shared-link files

The following are retained file identifiers, including all three shared-link cases.

| State and issuer | File | Declared SHA-256 |
| --- | --- | --- |
| DE 72760 | drug-2cb28106f6099b24 | a42d64ce5c84871576b7c52d03733d9063e16241efd445b028569bd20de00b3e |
| DE 72760 | drug-6379dae2517edfd9 | 1ca3895d51f49ac71cff78c72de551991ae709caea1021f2a173982481b89bdf |
| FL 67926 | drug-bdc020c73bdb0aae | 2902b0fd670d9c6253df7377933fb4cece3874bb166f3dabe308c59969626d54 |
| FL 67926 | drug-f78b9874050e81f3 | 2504e67104696324995f2d03beafe1bcf81e6a37717fe705ceadfd269dcd296e |
| IA 25896 | drug-1841a53284283fe6 | c19ada876ae9d573f506083e5e6e40d983a6fd7e4a24663fe3e6d26b601698cc |
| IA 25896 | drug-479c4e06a09a64fa | 6fa4e4afaed3ecfe9dc4218de2690b44a448433e80da502864852e54e65401ad |
| IN 11003 | drug-181e783b7f89f63f | cf9476c3e2b579f2b154381865e57c2bd5522961a9e5fa2efd3111c5bf323005 |
| IN 11003 | drug-45b3b6a5ed486cef | c231821df958f34c2c52cf47b2cfe0023cffeebc8070de567c51014dfc5868de |
| LA 38246 | drug-bdca09245cdf4a98 | 5e8ebcab0a924577966e439ad40bfb340757d11bb82793ff388405f45b5d543c |
| LA 38246 | drug-c54dacbf8079c519 | d25ea8006bbef8634c2361d6fe843aba179bce4fb7088f4fca6b379d2dfd5042 |
| MT 32225 | rx-4c3f84756336b934 | 13551d6571491d973ebac3e726a6da23153041dfef6c24d09ffc118555761cd2 |
| NC 17414 | drug-1c66a3400c541b7b | 03b50e0234d04b5ddb96e8acd522e94d17c9bd3a64ba88e38acdf84b5f978818 |
| NC 17414 | drug-8d8db6bd6229c479 | a52f399b9b6edcf35d2d92e043706e42c6e411f6bb474dca907f312d75f74b89 |
| NH 59025 | drug-285744139a4f39a4 | 08401db906a5f859dd2935e426994cf266d75fc6fc8b0c287c12195e28dd73af |
| NH 59025 | drug-7d23ac9156c0e3e7 | a4dedec0157317f249e1f1bb0df2689760deb75332ac08e1980baaaeeb85b7e7 |
| NH 59025 | drug-97f1ee3907bedec8 | 0f307ca2da491edb6d631ad394c3f7a508921f75543fbbc8d6e31157c6dff0ef |
| NH 59025 | drug-b11a4575b1dc933e | 37a653641a613465b7da79c4e8f0633cb2e17e5156275798735d3e55b5cc225a |
| OH 10337 | drug-af73ec8578179d15 | bf336bc0938f879acbab215cd81dfe7db97655bec579a5459ff9649bcb72dfa1 |
| OH 10337 | drug-d956debfa70cddaa | 254e3aa51f224ebc3311bca829bb9dde7491f688c0a3c527a39c6aa4ac8572e9 |
| SC 73107 | drug-656cd1ec2ee3d1d2 | 5ecd835ef9efbff7c8bb5be31971f57b38763ef95928865d0465ec8df52d9380 |
| SC 73107 | drug-70c598f8a4af1912 | 346b99b00de42af7cef3eda3dadd234b3f3b4137b89620cc5a8cdfdd49b35929 |
| SD 50305 | drug-196c798ee6a87958 | 49752c80ce888bae8e047d9a2c48b150ee20a4e211acd3f4ce2b2d261be5974c |
| SD 50305 | drug-e93d0da44ba08d9e | 14ed6569819daf19cab7139e9f5e27cd64ae8d4af5198527509ab4499f3dc874 |
| UT 42261 | rx-d36d96b0b77a7170 | 232b10cc8a22eac58e5431fcf64c202f6748eba41ac505c432f37fe20793d2e2 |
