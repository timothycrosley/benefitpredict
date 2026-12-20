#!/usr/bin/env bash
# Run in a review branch. Use a new local cache for each snapshot.
set -euo pipefail
cd "$(dirname "$0")/.."
cache=${1:?Supply a dedicated national cache directory}
# Check the private download destination before any national network calls.
python3 - "$cache" <<'PYTHON'
import sys
from pathlib import Path
from scripts.wa_storage import data_directory, reservation

with reservation(50 * 1024**3):
    data_directory(Path(sys.argv[1]))
PYTHON
python3 scripts/national_medicaid.py --monthly \
  ${MEDICAID_PREVIOUS:+--previous "$MEDICAID_PREVIOUS"}
uv run --frozen python scripts/national.py "$cache" --download
uv run --frozen python scripts/national_hcsc.py "$cache/hcsc"
uv run --frozen python scripts/national_ambetter.py "$cache/ambetter"
uv run --frozen python scripts/national_medica_mn.py "$cache/medica-mn"
uv run --frozen python scripts/national_eligibility.py "$cache/elig"
uv run --frozen python scripts/national_california.py "$cache"
uv run --frozen python scripts/national_georgia.py "$cache"
uv run --frozen python scripts/national_oregon.py "$cache"
uv run --frozen python scripts/national_ri.py "$cache"
uv run --frozen python scripts/national_sbc.py "$cache"
uv run --frozen python scripts/national_nj.py "$cache"
node scripts/national_nevada.cjs "$cache"
uv run --frozen python scripts/national_nevada.py "$cache"
node scripts/national_upmc.cjs "$cache"
uv run --frozen python scripts/national_pa.py "$cache"
uv run --frozen --with python-calamine==0.10.0 python scripts/national_ny.py "$cache/new-york"
uv run --frozen --with python-calamine==0.10.0 python scripts/national_idaho.py "$cache/idaho"
uv run --frozen python scripts/national_minnesota.py "$cache/minnesota"
uv run --frozen python scripts/national_virginia.py "$cache/virginia"
uv run --frozen python scripts/national_maine.py "$cache/maine"
uv run --frozen --with python-calamine==0.10.0 python scripts/national_massachusetts.py "$cache/massachusetts"
uv run --frozen python scripts/national_ct.py "$cache/ct"
uv run --frozen python scripts/national_il_benefits.py "$cache/illinois-benefits"
uv run --frozen python scripts/national_dc.py "$cache/dc"
uv run --frozen python scripts/national_colorado.py "$cache/colorado"
uv run --frozen python scripts/national_premiums.py "$cache/premiums"
uv run --frozen --with beautifulsoup4==4.15.0 python scripts/national_maryland.py "$cache/maryland"
uv run --frozen python scripts/national_uhc_sbc.py "$cache/uhc-sbc"
uv run --frozen python scripts/national_vermont.py "$cache/vermont"
uv run --frozen python scripts/national_approvals.py "$cache"
uv run --frozen python scripts/national_video.py
uv run --frozen python scripts/national_travel.py "$cache"
uv run --frozen python scripts/national_inputs.py "$cache"
uv run --frozen python scripts/national_drug_prices.py "$cache" --download
uv run --frozen python scripts/national_il_rx.py "$cache/illinois-benefits" "$cache/rxnorm.zip"
uv run --frozen python scripts/national_new_mexico.py "$cache/new-mexico"
uv run --frozen python scripts/national_maine_rx.py "$cache/maine"
node scripts/national_nc.cjs "$cache"
uv run --frozen python scripts/national_nc_retail.py "$cache/nc-sbc"
uv run --frozen python scripts/national_rx.py "$cache/mr" --download
uv run --frozen python scripts/national_kentucky.py "$cache/kentucky" "$cache/mr"
uv run --frozen python scripts/national_il_ambetter.py "$cache/illinois-ambetter" "$cache/mr"
uv run --frozen python scripts/national_louisiana.py "$cache/tiers/la"
uv run --frozen python scripts/national_tiers.py "$cache/tiers/sbc"
uv run --frozen python scripts/national_hcsc_retail.py "$cache/tiers/sbc"
uv run --frozen python scripts/national_clinicians.py "$cache" --download
uv run --frozen python scripts/national_pharmacies.py "$cache" --download
uv run --frozen python scripts/national_ambetter_network.py "$cache"
uv run --frozen python scripts/national_facilities.py "$cache" --download
uv run --frozen python scripts/national_facilities.py "$cache" --groups --download
uv run scripts/national_places.py "$cache" "$cache" --raw "$cache"
cargo build --release --manifest-path ingest/Cargo.toml
uv run --frozen python scripts/national_rates.py "$cache" --raw "$cache" --download
uv run --frozen python scripts/national_kaiser.py "$cache" --download
uv run --frozen python scripts/national_specialties.py "$cache" --raw "$cache"
uv run --frozen python scripts/national_sanford.py "$cache" --download
uv run --frozen python scripts/national_moda.py "$cache" --download
uv run --frozen python scripts/national_networks.py "$cache" --download
uv run --frozen python scripts/national_rate_gaps.py "$cache" --download
uv run --frozen python scripts/national_market_rates.py "$cache" --download
uv run --frozen python scripts/national_urgent.py "$cache"
uv run --frozen python scripts/national_cdphp_rates.py "$cache" --download
uv run --frozen python scripts/national_hospital_rates.py "$cache" --download
python3 scripts/national_benchmarks.py
python3 scripts/national_price_maps.py
uv run --script scripts/national_basemaps.py
python3 scripts/national_distance.py "$cache"
if ! node scripts/national_pharmacy_links.mjs --check; then
    echo 'Review pharmacy resource links before publishing.' >&2
fi
python3 scripts/national_report.py > "$cache/us-coverage.md"
uv run --with pytest python -m pytest -q tests/test_national.py tests/test_market_rates.py tests/test_national_medicaid.py
node --test tests/national.test.mjs tests/offline-rates.test.mjs tests/medicaid.test.mjs
cp "$cache/us-coverage.md" docs/us-coverage.md
python3 scripts/national_home.py
python3 scripts/source_directory.py
