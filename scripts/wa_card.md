---
language: en
tags:
- healthcare
- washington
---
# BenefitPredict Washington candidate

Private review copy. The archive contains gzip JSON. Open with the included Python reader and the checksum alongside the ZIP. The reader accepts a local bundle path. Use `bp.download("WA")` to open the local bundle. Call `wa.lookup("King", codes="73721, 71046")` on the returned reader to get exact code matches. Keep leading zeros when pasting codes.

The index maps CPT numbers, HCPCS Level II codes and MS-DRG keys to browse groups and lists service groups, counties and network dates. Each county has plan years, benefit designs, monthly premiums for ages through 14, then 15 through 64 and older, and drug list identifiers. See the statewide drug table for sampled medicines. Use the county's provider array ([name, city, offices], where offices counts the group's registered office addresses in the county) and the part named by the service group. Prices are keyed by billing code. Each price row contains a provider index, network, rate basis, specialty, modifier and distinct amounts in cents. The county spreads file prepends the group key to each row with over 30% variation across codes.

Rates are per unit, before benefits. Only rows marked negotiated are explicitly reported as such. A website route is weaker evidence than a verified plan link. Catalog coverage is limited. Some dates are unavailable. Group variants are provisional and may change. Do not assume that providers offer every service in a group. Prices are each network's latest disclosure, dated per network in the index. They are not plan-year rates: every plan year that uses a network shows the same prices. A network marked "shared file, provider scope unverified" (LifeWise Alpine) is priced from a file shared with another network that does not say which providers belong to which.

CPT is a registered trademark of the American Medical Association
