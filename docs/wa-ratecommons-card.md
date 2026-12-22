---
license: cc-by-4.0
---
# Washington workplace network benchmarks

Local pilot. BenefitPredict filtered and summarized [RateCommons Cigna](https://huggingface.co/datasets/ratecommons/cigna/tree/d707d21d5e37014eed97cb27a5367d612a2a6839/serving)
October 2026 Transparency in Coverage data under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
BenefitPredict labels and structure are also available under CC BY 4.0.
CPT is a registered trademark of the American Medical Association.

Join WA/prices.parquet network to WA/networks.parquet id. Each code, network
and basis has a group count and 25th, 50th and 75th percentiles in cents.
Five digits denote CPT and a letter followed by four digits denotes HCPCS.
Only unmodified professional fee-for-service amounts of at least $0.20 with
explicit office place of service 11 qualify. Separate fee schedules from
negotiated amounts. Take the median of distinct amounts within each billing
group, then interpolated quartiles across at least three groups.

A billing group needs a Washington NPI in the RateCommons state partition.
Groups may span states. Network names identify source files, not employer
enrollment, plan benefits or availability. There is no plan-year mapping,
specialty check, county assignment, service bundle or provider participation
guarantee. These exploratory benchmarks are separate from Marketplace
estimates and cannot determine patient costs.
