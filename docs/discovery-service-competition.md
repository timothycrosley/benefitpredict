# G0108 and 99406 retained evidence

Run `python -B -m scripts.discovery_service_competition` with pinned private local files. The aggregate output `build/discovery-va-consumer/service-competition.json` has SHA-256 `98347f0c67393c3868abb11e6b41926e5e518d0e2f0b910bcdd734b44f064159`. No provider identifiers, negotiated amounts or new price credits are included.

## G0108

The December 2, 2026 Centene panels include professional outpatient negotiated fee-for-service records at POS 11 without modifiers. Their expiration field is 12/31/9999, which does not confirm future eligibility. The check keeps modifier-specific and other-setting records separate. It uses provider groups observed for other services in retained Georgia Premier and Ohio evidence. It reads the small rate, rate-group, site-evidence and identity tables. It does not rescan full provider rosters.

| Panel | Groups overlapping other services | Distinct NPIs | NPI and biller pairs | NPIs with multiple billers | NPIs with multiple amounts | Pairs with multiple amounts |
|---|---:|---:|---:|---:|---:|---:|
| GA Premier | 7 | 256 | 299 | 37 | 2 | 0 |
| OH | 3 | 44 | 46 | 2 | 0 | 0 |

In Georgia six observed NPI and biller pairs span multiple groups. Only four groups overlap prior primary office evidence. In Ohio a single overlapping group contains two primary office leads. Neither specialty labels nor primary office records establish delivery of this service. The competition test is incomplete wherever an NPI participates in additional groups outside the retained subset. Keep results held pending service-specific participation at the exact site, billing identity, year, plan and review of every overlapping term. No relevant program roster was found in the checked metadata.

## 99406 and Virginia

The integration team's held review for 99406 finds 1,196 GA Premier and 570 Ohio plan-county leads with prior primary-site links. Those links concern other services. The review's G0108 primary-site field is zero by construction because its site join runs only for 99406. Neither code appears in the earlier site-evidence rows themselves.

Virginia's Sentara O1XHMO review reports fee schedules for both codes, plus percentage and per diem terms for G0108. It supplies no matching negotiated term for either. The Virginia [Silver](https://eoc.anthem.com/eocdps/0HAXIND01012027) and [Gold](https://eoc.anthem.com/eocdps/0J2WIND01012027) Anthem exchange contracts discuss outpatient education with qualification requirements on page 39 and cessation benefits on page 52. These are distinct plans and broad benefit clauses. They establish no Sentara or Centene code, provider, billing or price linkage.
