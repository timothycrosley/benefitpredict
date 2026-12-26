# Virginia Sentara consumer evidence

Reviewed December 25, 2026. Run `python -B -m scripts.discovery_va_sentara_consumer`
after SSD verification, with the retained discovery and primary inputs.
Run `python -B -m unittest tests.test_discovery_va_sentara_consumer` for the
rounding checks. The private output is build/discovery-va-consumer/review.json.

The [Virginia Marketplace carrier list](https://www.marketplace.virginia.gov/sites/default/files/2026-10/27PYCarriers%20%282%29.pdf)
includes Sentara Health Plans for 2027 individual medical coverage.
In the [Bureau of Insurance summary](https://www.scc.virginia.gov/media/sccvirginiagov-home/consumer-home/insurance/life--health/tips-guides--publications/2027-rate-request-summaries.pdf#page=33),
pages 33–34 give the carrier's area factors and exchange scope. Page 37
records September 11 approval of filing OPHL-134951183, NAIC 95281, at
22.7 percent. The annual average of $7,993.68 agrees with the regulator's
[monthly average](https://www.scc.virginia.gov/media/sccvirginiagov-home/consumer-home/insurance/life--health/tips-guides--publications/ratedataandmap2027.pdf)
of $666.14. Neither average is a consumer quote.

The retained [public exchange formulary](https://www.sentara.com/en/health-plans/vendor/machine-readable-data)
identifies exactly the same 12 base plans as the preliminary October CMS
extract. Only plan IDs and years are used. The primary team's separate
drug conflict exclusions remain intact. All preliminary rows share
VAN001 and VAS001. They span 133 full Virginia counties and independent
cities per plan. The state filing identifies 12 rating areas at the
carrier level without naming every plan.

For each of the 612 plan and age combinations, compare the monthly cents
in each area with area 9. Every ratio rounds to the filed factor at three
decimal places. A stricter test asks if all 12 cents values could result
from multiplying one common unrounded premium by the exact published
factors and rounding once. For positive prices, divide each price's
half-open rounding interval by its factor and intersect those intervals.
This succeeds for 611 combinations. For 20507VA1410068 at age 64 and over,
area 2 and area 7 bound incompatible intervals with a gap of approximately
0.024 cent. The check cannot distinguish undisclosed precision from
intermediate rounding. Neither comparison validates absolute prices.

The [official shopping guide](https://help.marketplace.virginia.gov/hc/en-us/articles/11972879533709-Window-Shopping)
describes a public plan preview. The public preview required personal inputs before
a plan-specific comparison. No demographics were submitted. The report adds no prices or plan-level county
certifications and preserves the source's preliminary status.

## Provider directory year check

Run `python -B -m scripts.discovery_va_directory` for an offline replay of the retained sample. The private aggregate result `build/discovery-va-consumer/directory-prefix.json` has SHA-256 `b5187e728b6a1d69518f3b38f61d829a9a31f36ef5c858241d5510688588e06a`.

The [publisher page](https://www.sentara.com/en/health-plans/vendor/machine-readable-data) links the [exchange directory](https://shc-p-001.sitecorecontenthub.cloud/api/public/content/exchange-provider-directory-json?v=b777a333). The integration team's December 25 HEAD receipt gives 174,071,865 bytes. Its HTTP 206 receipt at 17:40:53 UTC covers the first 131,072 bytes only, SHA-256 `6c1ea340eb135799fae7fa2c09dc31f8c4917deee74d68f4ee680981da01c591`. The incomplete last object was excluded.

All 43 complete facility records list September 9, 2025 as their update date. All 559 preferred HIOS links specify 2025 and 2026. Each facility lists the 12 identifiers shared by the 2026 Virginia SBE plan file and 2027 exchange formulary plus 20507VA1410075, absent from both reviewed rosters. The 2026 VAN001 network row has no directory URL. The linked [alternative directory](https://sentarahealthplans.healthsparq.com/healthsparq/public/#/one/insurerCode=SENTARA_I&brandCode=SENTARA&productCode=all&location=VA/machine-readable) exposed no downloadable plan metadata in the public text view. The prior InsurancePlan request returned HTTP 500 and was not retried.

No 2027 provider participation can be inferred from this sample or from the separate 2027 drug list. The rest of the directory remains unexamined.
