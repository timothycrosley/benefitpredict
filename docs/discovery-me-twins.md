# Maine 2027 Anthem contract comparison

Replay with `python -B -m scripts.discovery_me_twins` on the pinned local files. The private `build/discovery-me/twins.json` has SHA-256 `40b1c73b92487f90a6f0e45387bd296429a7de43ad074ea47d9d1b3301a526c4`. It records the source URL, digest, variant, page, original ID order and preliminary county leads. See [prior exchange roster review](discovery-me-anthem.md) for the issuer and year checks.

Each page 11 lists exactly three HIOS variants. Compare the full 14-character base ID after independently checking the -01 exchange and -00 off-exchange suffixes and January 2027 form labels. Six contracts change ID order. A position-based join would misassign 15 of 24 plans, affecting 80 of the 128 preliminary rows. These are hypothetical errors. The earlier checks used IDs.

| Exchange code | Off-exchange code | Eligibility page in both | Positions changed |
|---|---|---:|---:|
| 00Z2 | 0ABG | 109 | 0 |
| 020A | 0UNM | 108 | 3 |
| 03GN | 046Q | 106 | 2 |
| 075Z | 04D8 | 108 | 0 |
| 0A82 | 0AGD | 108 | 2 |
| 0AFH | 0UNX | 108 | 3 |
| [0AGB](https://eoc.anthem.com/eocdps/0AGBIND01012027) | [025L](https://eoc.anthem.com/eocdps/025LIND01012027) | 108 | 3 |
| 0T2B | 03GR | 108 | 2 |

Both channels describe the same six states under the page 1 network notice. The exchange certificates require Exchange qualification, Maine residence and residence in the applicable service area. Their eligibility clauses discuss intent to reside, job seeking and job commitments, address the parent or caretaker for applicants under 21 and include rules for tax households spanning multiple exchange service areas. The off-exchange certificates contain different eligibility wording. Preserve each channel's terms.

Across all 16 certificates the extracted text had no explicit Maine county name, county restriction, ZIP-code label or MES area identifier. The Washington occurrence belongs to a Washington, D.C. civil-rights address. The [preliminary CMS geography](https://downloads.cms.gov/files/2026-10-20-synthesis.zip) remains the source of MES003, MES005 and MES006 assignments. This comparison adds no verified county availability, premium or price.
