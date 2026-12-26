# Virginia Sentara fee review

The [December 1 index](https://mrfproddestinationdata.blob.core.windows.net/sentara-mrf-output/2026-12-01_Sentara-INN_index.json) routes all twelve [2027 formulary IDs](discovery-va-sentara-consumer.md) to both HMO1X and O1XHMO. Five IDs also have other titles pointing only to HMO1X. The disclosure date does not establish 2027 payment.

All 110,859 HMO1X clinician and billing identity pairs occur in O1XHMO. There are 754 differing compact fee keys. Exclude every shared biller and shared NPI. That leaves 789 compact rows for 100 organizations in 32 counties. Of 204 targeted links, 147 survived the single-biller and membership checks. Three other billing conflicts and three competing terms leave 141 unmodified fee links for 47 NPIs in 22 counties. They match the compact amount and include POS 11. They cover 39 physical therapy and eight primary care NPIs. No emergency, urgent care or education service is established by these links.

Keep all rows on hold. The directory prefix shows only 2025 and 2026 participation. The original setting, dates, site of service and participation for these particular providers still need verification. These fee schedules cannot establish negotiated prices.

Replay with `python -B -m scripts.discovery_va_sentara_sites` on the pinned private inputs, then `python -B -m scripts.discovery_va_sentara_terms`. Coordinate the first projection before rerunning. Use `scripts.discovery_va_directory` for the separate directory evidence. The December 25 private outputs are fees.json, fee-review.json and directory-prefix.json. Do not distribute individual rows.
