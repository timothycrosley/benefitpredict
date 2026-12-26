# Virginia HealthKeepers Fairfax County exceptions

Reviewed December 25, 2026. All 13 VAN001 VAS003 English individual on-exchange HMO documents identify Pathway X Tiered Hospital. This differs from the two [Tiered PCP and Hospital contracts](discovery-va-tiered.md). The [issuer roster](https://www22.elevancehealth.com/cms/PLANS_VA.json) links each plan to its summary. The first page of each summary links the contract.

Each contract cover identifies the City of Fairfax, Town of Vienna and the area east of State Route 123 as exceptions to issuer geography. The contracts also require residence within the applicable service area. The table links each contract and gives its residence page.

| HIOS plan | EOC | Page |
| --- | --- | --- |
| 88380VA0990015 | [0DP0](https://eoc.anthem.com/eocdps/0DP0IND01012027) | 100 |
| 88380VA0990018 | [0FUB](https://eoc.anthem.com/eocdps/0FUBIND01012027) | 100 |
| 88380VA0990020 | [0H9X](https://eoc.anthem.com/eocdps/0H9XIND01012027) | 100 |
| 88380VA0990031 | [0G71](https://eoc.anthem.com/eocdps/0G71IND01012027) | 100 |
| 88380VA0990033 | [0FU0](https://eoc.anthem.com/eocdps/0FU0IND01012027) | 100 |
| 88380VA0990035 | [0FQG](https://eoc.anthem.com/eocdps/0FQGIND01012027) | 100 |
| 88380VA0990036 | [0FN5](https://eoc.anthem.com/eocdps/0FN5IND01012027) | 100 |
| 88380VA0990037 | [0DMD](https://eoc.anthem.com/eocdps/0DMDIND01012027) | 100 |
| 88380VA0990040 | [0J2Y](https://eoc.anthem.com/eocdps/0J2YIND01012027) | 100 |
| 88380VA0990043 | [0DP9](https://eoc.anthem.com/eocdps/0DP9IND01012027) | 100 |
| 88380VA0990044 | [0FVK](https://eoc.anthem.com/eocdps/0FVKIND01012027) | 99 |
| 88380VA0990046 | [0DP2](https://eoc.anthem.com/eocdps/0DP2IND01012027) | 99 |
| 88380VA0990047 | [0FQF](https://eoc.anthem.com/eocdps/0FQFIND01012027) | 99 |

All 13 partial rows are Fairfax County 51059 with the same 37 preliminary ZIPs. Fairfax City 51600 has no listing here. Preserve street-level checks within the county. A mailing city or ZIP cannot establish a municipal boundary or a side of Route 123. A missing reference to a locality would not establish eligibility. The cover statement alone cannot validate county sales.

Run `python -B -m scripts.discovery_va_fairfax` offline with retained sources. The original ignored build/discovery-va-consumer/fairfax.json digest is 7a3d761eb5b8cbbfb3db4018e73105fec92d5510e0c513a9322ed9871dc967ed. Private raw/national-discovery/va-eoc-2027 on the verified data volume contains 13 PDFs totaling 22,775,313 bytes with individual source and digest sidecars. Keep the [ZIP dependency limits](discovery-va-dependencies.md).
