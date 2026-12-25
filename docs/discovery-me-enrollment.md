# Maine 2027 issuer enrollment evidence

Run `python -B -m scripts.discovery_me_enrollment` from the discovery worktree with the previously retained files. The ignored `build/discovery-hphc/enrollment.json` holds each variant's URL, source path, SHA-256, ID, document identifiers and enrollment clauses by page. The replay used only local evidence.

The [issuer catalog](https://www.harvardpilgrim.org/enroll/2027-me-individual-sob-sbc) supplies public summary links. Page 1 of each retained summary itself prints the full HIOS variant, coverage dates, medical, pharmacy and vision identifiers and a link to the corresponding contract page. This directly resolves the unique-title associations in the earlier handbook review. It also confirms the 12 base variant links in the [prior grid audit](discovery-hphc.md). The [base example](https://www.harvardpilgrim.org/plan-document/46976/sbc?effective_date=2027-01-01) shows 96667ME0310171-01. Its [limited counterpart](https://www.harvardpilgrim.org/plan-document/46981/sbc?effective_date=2027-01-01) prints -03 and uses a different contract link. Never infer the variant from shared medical and pharmacy identifiers.

All 12 base and 12 AI/AN limited variants have explicit IDs. All 12 base variants and three limited variants have retained linked handbooks. For 96667ME0310171-03, 96667ME0310173-03 and 96667ME0390001-03 the linked documents respectively match their own base handbooks byte for byte. Nine other limited variants retain no handbook finding. Do not transfer clauses to those variants.

| Base variants | Handbook scope | Definition | Residence | CoverME enrollment | Relocation |
|---|---|---:|---:|---:|---:|
| 96667ME0310171, 172, 174, 176 and 180 with -01 | [Six counties](https://www.harvardpilgrim.org/api/eocDocument/handbook/year/2027/PD0000202869.pdf) | 25 | 69 | 71 | 73 |
| 96667ME0310173, 175, 177 and 181 with -01 | [Multi-state area including Maine](https://www.harvardpilgrim.org/api/eocDocument/handbook/year/2027/PD0000202883.pdf) | 25 | 70 | 72 | 74 |
| 96667ME0390001, 002 and 003 with -01 | [Where plan providers are available](https://www.harvardpilgrim.org/api/eocDocument/handbook/year/2027/PD0000202890.pdf) | 26 | 70 | 72 | 74 |

The January 1 handbooks require Maine residence and maintaining a permanent residence in the applicable enrollment area at least nine months a year. They provide CoverME enrollment instructions and identify relocation outside the area as a failure to meet eligibility requirements. Other terms still apply.

The five limited-area HMOs name Aroostook, Hancock, Penobscot, Piscataquis, Somerset and Washington. The handbook allows additions and deletions. This yields 30 exact base plan and county enrollment references and six overlapping references for a single limited variant. County sales, current amendments, ZIP eligibility and premiums remain unresolved. No release or integration changes.
