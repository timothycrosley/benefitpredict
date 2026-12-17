# Washington price publication standard

Use the Washington website's price rules for this candidate. The Goal 3 verifier has no role in publication. Passing these screens means a billing group has a plausible contract amount. It does not establish that a particular clinician will perform the service, that a plan will pay or what a patient owes.

## From disclosure to price

1. Use the plan's year, county and network route and the applicable provider roster. Join provider references within their own source. Assign Washington practices by registry location and county, using the site's ZIP and city corrections. Group providers by billing organization within county. Count a group's offices from its in-network office NPIs plus other registry offices in the county with the same legal name and taxonomy, and show the group in the city with most of its offices. Name a group by the brand after "DBA" when an insurer gives one. Apply known network exclusions in King. Drop a network presence below 10% of the organization's largest roster when that roster has at least 20 providers. Carry the site's referral warnings.
2. Use dollar amounts at least **$0.20**. The site's actual test excludes percentage and per diem. It can keep a fee schedule, derived rate or even a blank type. Preserve the source basis separately and call blank types unspecified. Only the negotiated label signifies an explicitly negotiated amount.
3. Prefer unmodified prices. Otherwise accept only RT, LT, 25, KX and 95 in any combination. For equipment prefer exactly the requested rental or new-purchase modifier, then allow extra modifiers without conflicting rental, purchase or used status. An unmarked price is a last resort for purchase only. Reject other combinations, including component-only scan fees.
4. Allow missing place of service, custom values beginning with CSTM, or a match to a service's allowed settings. Prefer professional over institutional pricing by adding ten rank points to institutional prices except for UnitedHealthcare. Use the best surviving rank.
5. Match provider specialty to the service. Require three qualifying providers or at least 20% of the practice. Imaging and mammography need a matching organization or three qualifying providers. Apply the site's exclusions for veterans' care and its named sleep clinic exceptions. Equipment needs a supplier, national group or small practice with at most twelve individuals.
6. Use the median weighted by distinct matching provider identifiers per rate, capped at 50, rounded to cents. The site requires every component of a bundle and multiplies by quantity. Keep prices from one fifth through three times the comparison median, inclusive. Use King's comparison pool separately from the rest of Washington. Do not substitute an insurer estimate for missing provider evidence.

The controlling implementations are [price selection](../src/benefitpredict/regions/wa/king/prices.py), [service definitions](../src/benefitpredict/regions/wa/king/services.py), [site assembly](../src/benefitpredict/regions/wa/king/build.py) and [county rules](../src/benefitpredict/regions/wa/county_rates.py).

## Washington candidate scope

The export quotes individual billing units. It does not quote complete visits, bundled site estimates or hospital episodes assembled from multiple charges. It screens by unit, reported code system, price basis, specialty and modifier before grouping. The expanded specialty and setting assignments outside the site's catalog are proposals in [the lookup rules](../scripts/wa_lookup.py). Prices are each network's latest disclosure, labeled with its date. They are not plan-year rates: plan years differ only in plan terms (premiums, cost sharing and network), and every plan year that uses a network shows its latest prices (owner decision, 2026-12-16). A network priced from a file shared with another network that does not tag providers by network is labeled "provider scope unverified". Missing dates and missing network evidence stay missing.

Use authored anchor names for common services. Other proposed families share a specialty, a narrow code neighborhood and statewide median prices within 30% of the lowest median in each band. Letter suffixes distinguish provisional variants within a family. They do not assert clinical equivalence or persist across versions. Keep each distinct amount. Report every multi-code cell with highest price greater than 1.30 times the lowest, holding county, provider, network, rate basis, specialty and modifier fixed. Key each price by its CPT number, HCPCS Level II code or MS-DRG identifier. Show the BenefitPredict group name alongside it. Exclude CDT codes and all CPT and CDT descriptors.

## Refresh and release boundary

Run the builder locally with the data SSD checks in AGENTS.override.md. Use retained normalized evidence when available. For fresh input stream each source through a digest and parser in refresh-owned scratch. Delete any owned raw spool immediately after successful filtering and verification. Preserve existing source archives and releases. Keep the candidate, checksums and audit results only. Validate decompressed files and archive members before promotion. An out-of-scope price key or known descriptor match blocks release. The local deny list is evidence from available sources, not a complete licensed terminology reference. Distribution needs a separate decision.

## Running locally

From the repository root run `.venv/bin/python -B -m scripts.wa_simple` on the verified host. The storage guard reserves space before each run. The builder reads the pinned plan catalog, local normalized tables and registry, and streams two existing original archives for independent checks. It creates no raw copies. A temporary directory owns all new scratch and is removed on exit.

From the resulting release directory use Python 3.11 or later.

```python
import bp
wa = bp.download("WA")
plans = wa.plans("King", 2026)
group = next(k for k,v in wa.groups.items() if v["name"].startswith("Knee or other"))
rows = wa.lookup("King", group=group)
exceptions = list(wa.spreads("King"))
```

For pasted input pass a string or list using `wa.lookup("King", codes=pasted)`. Each return value identifies its billing code and browse group. A copied reader can use `BP_WA_BUNDLE`. Serve only the website directory with a local static server, for example `python3 -m http.server --bind 127.0.0.1 --directory website`. The preview loads a county plan file and only the requested price parts on demand.
