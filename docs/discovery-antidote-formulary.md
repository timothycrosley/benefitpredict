# Antidote 2027 formulary links and service areas

Reviewed December 25, 2026 using indexed issuer pages and three retained
plan files. See [earlier review](discovery-antidote.md) for medical
pricing holds and separate SBC corrections.

## Exact record scope

In `staging/national-coverage/review-89ij5u66/inventory.sqlite`, join
`directory_file.name` to `directory_lead.name` with year 2027. Verified
each file's byte digest and exact set of 14-character plan IDs against
that join. All records give only year 2027 and last update 2026-09-22.

| File | IDs | SHA-256 |
| --- | ---: | --- |
| [plan-5d5d48c4b04f8495](https://api.antidotehealth.ai/antidote-plan-az-2027.json) | 28 | `47635468a1b0506ae73daf40ae8f831787c7f48013d4a631805d8553a8ebc31c` |
| [plan-ab6c8d90907b7718](https://api.antidotehealth.ai/antidote-plan-oh-2027.json) | 28 | `46cd90adad6324bb3721b40cf6f51d87e44ec7b9368d2f7fa93ce4d915d00c82` |
| [plan-898f51a3aebe09a1](https://api.antidotehealth.ai/antidote-plan-tx-2027.json) | 43 | `eeec1374bf69deb4e209afe280bebc6e5c7b6ded4adc6496e66e56780476a7a1` |

## Pharmacy exceptions

The [issuer medication hub](https://www.antidotehealth.com/insurance/find-medications)
separates 2027 and 2026 links and lists employer options separately.
Retain the following state search pages as leads alongside original
`formulary_url` values. No redirect, plan-level equivalence or drug
coverage was tested.

- [Ohio IFP 2027](https://www.antidotehealth.com/insurance/find-medications/oh-ifp-2027).
  In file order the 28 URL endings advance from `oh-ifp-27` through
  `oh-ifp-54` in single steps. They do not identify 28 coverage years.
- [Arizona IFP 2027](https://www.antidotehealth.com/insurance/find-medications/az-ifp-2027).
  All rows have `az-ifp-27` instead.
- [Texas IFP](https://www.antidotehealth.com/insurance/find-medications/tx-ifp).
  The page title lacks a year. The 43 file rows use `tx-2027`.
  Keep all 16 off-exchange rows separate.

Each record has five drug tiers with mail order enabled and four
channels per tier covering one and three months at retail or by mail.
These 1,980 entries describe cost sharing only. Read the active option
along with the number. In both 31981OH0010050 and 68445AZ0010050, all
16 nonpreventive channel entries have zero coinsurance **after** the
deductible. The preventive tier uses no charge. Both records point to
a different plan's SBC, so use the earlier review for document matching.

## Geographic checks

The [issuer coverage overview](https://www.antidotehealth.com/insurance/coverage-areas/coverage-areas)
and individual state material provide issuer-level evidence. To compare
county sets, lowercase bare county names, sort, join with a vertical bar
and SHA-256 hash the UTF-8 bytes without a trailing newline.

| State page | Overview counties | Overview county set SHA-256 |
| --- | ---: | --- |
| [Arizona](https://www.antidotehealth.com/insurance/coverage-areas/arizona-health-plans) | 3 | `1d715ab4e290f9668e867b3fbccb991c1ad290bb4413a5cb271cc0f34f8e3b6d` |
| [Ohio](https://www.antidotehealth.com/insurance/coverage-areas/antidote-plans-in-ohio) | 51 | `81b9f47320e996fbad419bf78ec01d319b2940f249c0e340dc087f056ac48ff0` |
| [Texas](https://www.antidotehealth.com/insurance/coverage-areas/antidote-plans-in-texas) | 18 | `59dcf2332321c4d89728e26102cb496352271995a91d0c6081d1efc6025655d6` |

Texas confirms all 18 names and says Complete is off exchange only.
This agrees with 11819TX003 suffixes 0110, 0111, 0126, 0127, 0130 and
0131. The exclusion does not transfer to Complete designs in Ohio or
Arizona. Preserve plan-specific county, ZIP and exchange checks.

The [2027 Georgia state page](https://www.antidotehealth.com/insurance/coverage-areas/georgia-health-plans)
lists **Bryan** in addition to the 28 counties named on the overview.
The coordinator independently matched 29 counties across 30 plans.
Retain Bryan and record the overview omission. This review adds no
listings, medical prices or pharmacy rates.
