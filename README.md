# BenefitPredict

**Open-source, best-effort healthcare cost prediction before your EOB.**

Build a list of the care and prescriptions you expect in a year in plain English and compare real negotiated prices across all **8 active 2027 King County / Seattle WA Healthplanfinder insurers** using federal **Transparency in Coverage (TiC)** Machine-Readable Files (MRFs) — computed **100% privately in your browser** from ~350 KB of static JSON shards.

## What's Included (2027 King County, WA)

- **All 8 Active 2027 King County ACA Carriers:** Regence BlueShield, Premera Blue Cross, BridgeSpan, Ambetter (Coordinated Care), Community Health Plan of Washington (CHPW), Wellpoint Washington, Kaiser Permanente WA, and Molina Healthcare of WA *(plus LifeWise WA behind an opt-in 2026 reference toggle, since LifeWise exited King County effective Jan 1, 2027)*.
- **109 Plain-English Everyday Services & Prescriptions (10 Categories):** Doctor & Virtual Care, Prescriptions & Meds (with WA's \$35 insulin cap & pharmacy "lesser-of" rule), Mental Health, Bloodwork & Labs, X-Rays/MRIs/CTs, Physical Therapy/Chiro/Acupuncture, Women's Health & OB-GYN, Dermatology & Allergy, Common Procedures & Preventive, and CPAP & Sleep Supplies — with CPT/HCPCS/Rx codes shown alongside plain English so you can verify with your clinic or pharmacy.
- **Real 2027 Cost-Sharing Simulation:** Models ACA \$0 preventive services, dedicated virtual care copays (e.g., Regence Bronze Essential 9000's \$0 virtual care), upfront office-visit copays, cumulative deductibles, post-deductible coinsurance, OOP maxes, CMS 3:1 age-adjusted premiums, and optional monthly subsidies.
- **High-Speed Rust + DuckDB Full-MRF Pipeline:** Includes a streaming Rust ingestor (`ingest/`) capable of turning multi-GB insurer `.json.gz`/`.json.zip` files (400M+ rows) into compressed Parquet tables queryable in <50 ms via DuckDB.
- **100% Static & Private:** Zero accounts, zero cookies, zero tracking, zero backend — deploys directly to GitHub Pages via `.github/workflows/deploy-pages.yml`.

## Local Preview & CLI

```bash
# Preview the static web app locally
python3 -m http.server 8000 --directory site

# Sync latest carrier MRFs for all catalog codes
uv run benefitpredict sync --carriers regence,premera,bridgespan,ambetter,chpw,wellpoint,kaiser,molina --bundle all

# Rebuild static JSON shards for GitHub Pages
uv run benefitpredict build-site --out site

# Run unit tests
uv run --with pytest pytest
```

## Disclaimer

BenefitPredict is an independent, **best-effort** open-data estimator — not medical, legal, or insurance advice. Insurer MRFs reflect typical in-network professional fees and may omit hospital outpatient facility fees or provider-specific BlueCard contracts. Always confirm in-network status, facility fees, and exact plan benefits with your insurer and provider before booking care.
