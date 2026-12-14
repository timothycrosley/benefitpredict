"""Summarize default US comparison catalogs after the directory and plan builds."""

import gzip
import json
import statistics
import subprocess
from collections import Counter
from pathlib import Path

if __package__:
    from .national_home import description
    from .national_levels import CENSUS, CMS, SOURCE, level, washington
else:
    from national_home import description
    from national_levels import CENSUS, CMS, SOURCE, level, washington

US = Path(__file__).resolve().parents[1] / "site/us"


def read(path):
    return json.loads(path.read_bytes())


def report():
    totals = Counter()
    refs = read(US / "prices/index.json")
    ambetter = set(refs["counties"])
    kaiser = set(refs["kaiser"])
    sanford = set(refs["sanford"])
    networks = set(refs["networks"])
    moda = set(refs["moda"])
    sizes = []
    directory_sizes = []
    origin_sizes = []
    origins = set()
    measured = Counter()
    facility_plans = set()
    facility_states = set()
    facility_sizes = []
    facility_rows = 0
    unmapped = 0
    group_plans = set()
    group_states = set()
    group_sizes = []
    group_rows = 0
    audit = json.loads(
        subprocess.check_output(
            ["node", Path(__file__).with_name("national_rx_audit.mjs")]
        )
    )
    offline = json.loads(
        subprocess.check_output(
            ["node", Path(__file__).with_name("national_offline_audit.mjs")]
        )
    )
    examples = json.loads(
        subprocess.check_output(
            ["node", Path(__file__).with_name("national_examples_audit.mjs")]
        )
    )
    baseline = read(SOURCE)
    selections = baseline["selections"]
    progress = Path(__file__).with_name("national_progress.md").read_text().strip()

    population = baseline["population"]
    ready = set(examples["ready"])
    negotiated = set(examples["negotiated"])
    states = read(US / "data/states.json")
    if selections.keys() != states.keys():
        raise ValueError("Enrollment and market lists disagree")
    print("# US comparison coverage\n")
    print(
        f"Ranked by [CMS 2026 open enrollment plan selections]({CMS}), including renewals. County rankings and shares use [Census July 2025 population estimates]({CENSUS}). The first 15 markets target Level 3. The others target Level 2.\n"
    )
    print(
        "Levels are cumulative. Level 1 requires 2027 plans and premiums with a working subsidy estimate in every county. The audit checks one adult earning $35,000 across rating areas and listed ZIP restrictions. It uses age 40 for age-rated premiums and checks all eight household tiers in New York and Vermont. Level 2 requires matched drug lists on at least 90% of unique plans. Level 3 adds pharmacy and clinician plan matches in the largest county. Level 4 adds plan-matched negotiated clinic prices in counties with over half the population. Derived amounts and nonlocal samples are excluded from this share. A dash means Level 1 has not been verified. The progress log identifies the sources checked for each unavailable level. Oregon and New York use separate county benchmarks. New York passes the pricing calculation provisionally because county availability still depends on continuing plan IDs. See the [2027 premium review](us-premium-audit.md).\n"
    )
    print(
        "Largest county counts show matched pharmacies and clinicians. Connecticut’s historical county boundaries differ from the Census planning regions. [Washington’s separate audit](wa-coverage.md) supplies its plan counts. The detailed totals below the table exclude Washington. The Rates column includes benchmarks. Listings are counted before ZIP restrictions.\n"
    )
    print(
        "| Market | 2026 selections | Coverage level | Target | What you can compare | Largest county (Rx / clinicians) | Negotiated population | Year | Counties | Plans | With drug lists | Complete 2027 lists | With Rx estimates | Rates | Pharmacies | With plan matches | Clinician listings | With plan matches | Hospitals | Health centers |"
    )
    print("|---" + "|---:" * 3 + "|---" + "|---:" * 15 + "|")
    for rank, code in enumerate(
        sorted(selections, key=selections.get, reverse=True), 1
    ):
        state, year = states[code]
        target = 3 if rank <= 15 else 2
        prefix = f"| {state} | {selections[code]:,} |"
        if code == "WA":
            score, n, matched = washington(US.parent / "wa/data")
            print(
                f"{prefix} {score or '—'} | {target} | {description(code, 2027, n, matched, 0, 0)} | King County (see WA audit) | — | 2027 | 39 | {n} | {matched} | {matched} |"
                + " — |" * 8
            )
            continue
        counties = read(US / "data" / (code + ".json"))
        fips_prefix = next(iter(counties))[:2]
        expected = {f for f in population if f.startswith(fips_prefix)}
        largest = max(expected, key=population.get)
        matches = "—"
        stores = docs = 0
        share = sum(population[f] for f in expected & negotiated) / sum(
            population[f] for f in expected
        )
        supplement = US / "data" / (code + "27")
        current = supplement.is_dir()
        if current:
            year = 2027
        c = Counter()
        plans = {}
        rx_folder = US / "rx"
        if current:
            rx_folder = rx_folder / "2027"
        rx = read(rx_folder / (code + ".json"))
        for fips, (name, _, key) in counties.items():
            before = c["stores"], c["docs"]
            file = (
                supplement / (fips + ".json")
                if current
                else US / "data" / code / (key + ".json")
            )
            sizes.append(len(gzip.compress(file.read_bytes(), 6)))
            ids = {p["id"]: p for p in read(file)["plans"]}
            plans.update(ids)
            eligible = {pid + "@27" for pid in ids} if current else ids.keys()
            c["counties"] += 1
            c["rates"] += (
                fips in ambetter
                or fips in kaiser
                or fips in sanford
                or fips in moda
                or fips in networks
            )
            local = read(US / "places" / (fips + ".json"))
            origin_file = US / "places" / "centers" / (fips + ".json")
            points = read(origin_file)
            if points:
                origins.update(points)
                origin_sizes.append(len(gzip.compress(origin_file.read_bytes(), 6)))
            tiered = False
            for group, mask, indices in local.get("pharmacyLevels", []):
                tiers = {
                    level
                    for pid, level in zip(local["matches"][group], mask, strict=True)
                    if pid in eligible
                }
                if tiers & {"p", "n"}:
                    tiered = True
                    c["tiered"] += len(indices)
                if "p" in tiers:
                    c["preferred"] += len(indices)
            c["tierCounties"] += int(tiered)
            for row in local["sites"]:
                if points and (row[7] or row[4] in local["points"] or row[4] in points):
                    measured[row[0]] += 1
                c[row[0]] += 1
                if (
                    row[0] == "Pharmacy"
                    and isinstance(row[6], int)
                    and eligible & set(local["matches"][row[6]])
                ):
                    c["stores"] += 1
            folder = US / "places" / fips
            practice_file = folder / "groups.json"
            if practice_file.exists():
                practice_data = read(practice_file)
                group_rows += len(practice_data["sites"])
                group_states.add(code)
                group_sizes.append(len(gzip.compress(practice_file.read_bytes(), 6)))
                for ids in practice_data["matches"]:
                    group_plans.update(ids)
            facilities = folder / "facilities.json"
            if facilities.exists():
                directory = read(facilities)
                facility_sizes.append(len(gzip.compress(facilities.read_bytes(), 6)))
                facility_rows += len(directory["sites"])
                unmapped += len(directory.get("unmapped", []))
                facility_states.add(code)
                for group in directory["matches"]:
                    facility_plans.update(group)
            doc = read(folder / "index.json")
            size = len(gzip.compress((folder / "index.json").read_bytes(), 6))
            c["clinicians"] += doc["count"]
            located = [
                bool(points and (place[2] in doc["points"] or place[2] in points))
                for place in doc["places"]
            ]
            for group in doc["groups"]:
                size += len(gzip.compress((folder / (group + ".json")).read_bytes(), 6))
                rows = read(folder / (group + ".json"))
                measured["clinicians"] += sum(located[row[3]] for row in rows)
                c["telehealth"] += sum(len(row) == 6 and row[5] == 1 for row in rows)
                c["docs"] += sum(
                    1
                    for row in rows
                    if len(row) > 4
                    and row[4] is not None
                    and eligible & set(doc["matches"][row[4]])
                )
            directory_sizes.append(size)
            if fips == largest:
                stores, docs = c["stores"] - before[0], c["docs"] - before[1]
                matches = f"{name} ({stores:,} / {docs:,})"
        c["plans"] = len(plans)
        c["summaryApprovals"] = sum(
            bool(p.get("summaryApprovals")) for p in plans.values()
        )
        notes = US / "approvals" / f"{code}{year}.json"
        if notes.exists():
            matched = read(notes)["plans"]
            c["approval"] = sum(pid + "-01" in matched for pid in plans)
        filings = US / "filings" / f"{code}{year}.json"
        if filings.exists():
            filing = read(filings)
            for pid in plans:
                entries = filing["plans"].get(pid + "-01", [])
                c["filings"] += bool(entries)
                c["prevention"] += any(
                    filing["notes"][i][0] == "Eligible preventive care" for i in entries
                )
        c["visitCaps"] = sum(
            any(
                v.get("unit") in ("Visit(s) per Year", "Visit(s) per Benefit Period")
                for v in p.get("limits", {}).values()
            )
            for p in plans.values()
        )
        c["examples"] = sum(
            len(p.get("examples", [])) == 3 and None not in p["examples"]
            for p in plans.values()
        )
        c["family"] = sum(
            bool(p.get("family"))
            and all(
                None not in pair for pairs in p["family"].values() for pair in pairs
            )
            for p in plans.values()
        )
        c["extras"] = sum(bool(p.get("includes")) for p in plans.values())
        c["rx"] = len(plans.keys() & rx.keys())
        # Listing totals include provisional matches, which cannot qualify a market.
        verified = 0
        for key, count in Counter(rx[pid] for pid in plans.keys() & rx.keys()).items():
            data = read(rx_folder / (key + ".json"))
            if (
                data.get("year") == 2027
                and data.get("rows")
                and not data.get("partial")
            ):
                verified += count
            elif code == "PA" and data.get("partial"):
                c["partialRx"] += count
        score = level(
            year == 2027 and expected == counties.keys() and expected <= ready,
            verified,
            len(plans),
            stores,
            docs,
            share,
        )
        c["completeRx"] = verified
        c["pricedRx"] = audit["states"][code]
        c["denials"] = sum("denied" in p.get("claims", {}) for p in plans.values())
        for k in ["rates", "stores", "docs", "rx", "tiered"]:
            if c[k]:
                totals[k + "Markets"] += 1
        totals.update(c)
        print(
            prefix,
            score or "—",
            "|",
            target,
            "|",
            description(code, year, len(plans), verified, c["stores"], c["docs"]),
            "|",
            matches,
            "|",
            f"{share:.1%}",
            "|",
            year,
            "|",
            " | ".join(
                f"{c[k]:,}"
                for k in [
                    "counties",
                    "plans",
                    "rx",
                    "completeRx",
                    "pricedRx",
                    "rates",
                    "Pharmacy",
                    "stores",
                    "clinicians",
                    "docs",
                    "Hospital",
                    "Health center",
                ]
            ),
            "|",
        )
    print("\n## Separate 2027 subsidy calculators\n")
    print(
        "The first count tests a federal credit for one adult earning $35,000 in every county and listed ZIP. The second counts 2027 comparison cards with a gross premium for that adult. A benchmark can support a credit estimate even when individual plan prices are missing. Historical catalogs and standalone issuer guides are excluded.\n"
    )
    print("| Market | Counties passing / tested | Priced listings / current listings |")
    print("|---|---:|---:|")
    for code, check in sorted(examples["referenceChecks"].items()):
        priced = (
            f"{check['priced']:,} / {check['listings']:,}"
            if check["listings"]
            else "Historical catalog"
        )
        print(
            f"| {states[code][0]} | {check['passed']} / {check['counties']} | {priced} |"
        )
    print("\n" + progress + "\n")
    print("## Coverage details")
    print(
        f"\n{totals['approval']:,} base plans have at least one medical benefit note mentioning preapproval in CMS filings. Another {totals['summaryApprovals']:,} have preapproval notes from insurer benefit summaries. Notes may describe exceptions or conditional requirements. Missing notes do not establish that approval is unnecessary."
    )
    print(
        f"\n{totals['filings']:,} base plans have searchable filing explanations or exclusions. Of those, {totals['prevention']:,} include a note for the preventive care, screening and immunization benefit. Notes can be generic and are separate from the cost-sharing rules."
    )
    video = examples["video"]
    print(
        f"\n{video['plans']:,} base plans have a reviewed $0 virtual visit option. This includes {video['Primary care']:,} for primary care, {video['Urgent care']:,} for urgent care and {video['Outpatient mental health']:,} for outpatient mental health. A plan can have several options. Provider and service restrictions apply."
    )
    rewards = examples["rewards"]
    print(
        f"\n{sum(rewards.values()):,} base plans match a reviewed 2027 insurer rewards program ("
        + ", ".join(f"{name} {count:,}" for name, count in sorted(rewards.items()))
        + "). These are program matches, not individual eligibility determinations. Rewards are excluded by default."
    )
    references = {
        p.stem[:2]: len(read(p)["counties"])
        for p in sorted((US / "premiums").glob("??2027.json"))
    }
    historical = sum(
        n
        for code, n in references.items()
        if not (US / "data" / (code + "27")).is_dir()
    )
    print(
        f"\nSeparate 2027 premium benchmarks and personal quote comparisons cover {sum(references.values()):,} county areas in {', '.join(references)}. Of these, {historical:,} have only historical 2026 plan catalogs. Benchmarks are excluded from plan-level coverage counts."
    )
    participation = [
        area["carriers"]
        for path in (US / "premiums").glob("??2027.json")
        for area in read(path)["counties"].values()
        if area.get("carriers")
    ]
    partial = sum(any("zips" in offer for offer in offers) for offers in participation)
    print(
        f"\nSeparate 2027 carrier guides in Kentucky and Virginia cover {len(participation):,} county areas. {partial} have ZIP-specific carrier restrictions. Virginia lists intended participation. These listings do not verify plan prices or provider networks."
    )
    missing = examples["missingPremiums"]
    priced = examples["listings"] - sum(missing.values())
    print(
        f"\n{priced:,} of {examples['listings']:,} plan listings in 2027 catalogs have a base premium at age 40 for at least one rating area in the county. This counts each plan once per county before eligibility, ZIP restrictions and savings. Manually entered quotes are excluded."
    )
    if missing:
        print(
            "\nMissing base premiums by market · "
            + ", ".join(f"{code} {n:,}" for code, n in sorted(missing.items()))
            + "."
        )
    print(
        f"\nThe offline export audit reproduced {offline['prices']:,} provider price rows across {offline['schedules']:,} schedules in {offline['countyAreas']:,} county areas outside Washington. It compares one eligible plan per county schedule to the interactive calculator, including ZIP restrictions and rows without cost sharing. The audit tries the historical catalog when a plan ID has no current match. The year identifies the plan catalog. Prices can be older. Rows can repeat between schedules. The same audit checked {offline['contactRows']:,} organization contacts across {offline['contactCounties']:,} county areas. Contacts count once per group within a schedule and can repeat across plans. Registry addresses may differ from the service location.\n"
    )
    print("| Catalog | Negotiated | Fee schedules | Derived |")
    print("|---|---:|---:|---:|")
    for year in sorted({k.split("-")[0] for k in offline["byType"]}, reverse=True):
        counts = [
            offline["byType"].get(year + "-" + t, 0)
            for t in ("negotiated", "feeSchedule", "derived")
        ]
        print(f"| {year} | {counts[0]:,} | {counts[1]:,} | {counts[2]:,} |")
    urgent = offline["urgent"]
    if urgent["npis"]:
        print(
            f"\nUrgent care exports include {urgent['negotiated']:,} negotiated prices and "
            f"{urgent['feeSchedule']:,} fee schedule prices for {urgent['npis']:,} distinct "
            f"organization NPIs across {urgent['counties']:,} county areas in "
            f"{len(urgent['states'])} markets. The audit checks for a unique positive price "
            "per NPI, schedule, county and visit code. The same organization may appear "
            "in multiple schedules. Visit prices exclude additional tests and procedures."
        )
    admissions = offline["inpatient"]
    if admissions["prices"]:
        print(
            f"\nThe negotiated counts include {admissions['prices']:,} inpatient hospital prices for {admissions['codes']:,} diagnosis groups in {admissions['counties']:,} county areas across {len(admissions['states'])} states ({', '.join(admissions['states'])}). A hospital price alone does not establish a price for an office visit, a separate clinician bill or newborn care."
        )
    map_sizes = [
        len(gzip.compress((US / f"prices/maps/{county}.json").read_bytes(), 6))
        for county in ambetter | kaiser | moda | networks
    ]
    print(
        f"\nBilling group prices can be mapped in {examples['mappedPrices']:,} county areas with 2027 catalogs. In {examples['multipleZips']:,} areas the same service has prices in at least two ZIPs. This requires a matching plan or product, a listed service benefit, a related specialty and a known ZIP center. Counts exclude ZIP-specific schedules and precede household filters. Of the price listings with matching 2027 plans or products, {examples['contacts']:,} distinct billing group contacts in {examples['contactCounties']:,} counties have a registry address and phone number. The median on-demand map file is {statistics.median(map_sizes) / 1024:.1f} KiB compressed and the largest is {max(map_sizes) / 1024:.1f} KiB."
    )
    print(
        f"\nIndividual service search can price at least one visit, test or supply on a non-catastrophic base plan in {examples['individual']:,} of {examples['current']:,} county areas with 2027 data. The median is {examples['medianServices']} services per area before household and ZIP filters. In {examples['localIndividual']:,} areas at least one service uses a county benchmark. Another {examples['historicalIndividual']:,} areas have historical comparisons using nonlocal samples only."
    )
    print(
        f"\nAdditional care examples can be priced in {examples['priced']:,} of {examples['current']:,} county areas with 2027 data, including {examples['withoutLocalFiles']:,} with no local rate file. In {examples['local']:,} areas at least one example uses only county prices. This tests a complete example for one member on at least one non-catastrophic base plan before ZIP and household filters. Nonlocal samples never count toward the Rates column."
    )
    print(
        f"\nAll three standardized patient cost examples (birth, diabetes and fracture) are available for {totals['examples']:,} of {totals['plans']:,} base products. Reduced cost-sharing variants are counted separately from their base plan in the calculator and excluded from this count."
    )
    print(
        f"\nComplete family deductible and out-of-pocket thresholds are available for {totals['family']:,} of {totals['plans']:,} base products. This requires both per-person and group amounts for all medical and drug balances. A missing drug threshold alone does not block a medical estimate."
    )
    print(
        f"\nPractice group directories cover {group_rows:,} locations across {len(group_plans):,} products in {len(group_sizes):,} counties and {len(group_states)} states. The largest compressed county file is {max(group_sizes) / 1024:.1f} KiB. A group listing does not establish individual clinician participation."
    )
    print(
        f"\nSeparate facility directories contain {facility_rows:,} listings for {len(facility_plans):,} products across {len(facility_sizes):,} counties in {len(facility_states)} states. The median compressed file is {statistics.median(facility_sizes) / 1024:.1f} KiB. Of these, {unmapped:,} lack a usable street address and stay out of map and distance results. Listings may overlap the general hospital directory and do not establish individual clinician participation."
    )
    print(
        "\nThe median initial compressed county plan JSON is",
        round(statistics.median(sizes) / 1024, 1),
        "KiB. The largest is",
        round(max(sizes) / 1024, 1),
        "KiB. This calculation uses gzip level 6 and excludes the application shell and separately loaded data.",
    )
    print(
        f"\nDistance filters support {len(origins):,} distinct starting ZIP areas across {len(origin_sizes):,} county areas. Approximate distances are available for {measured['clinicians']:,} clinician listings and {measured['Pharmacy']:,} pharmacy registrations before network filters. The median on-demand ZIP file is {statistics.median(origin_sizes) / 1024:.1f} KiB compressed and the largest is {max(origin_sizes) / 1024:.1f} KiB."
    )
    print(
        f"\nClinician data loads on demand for one county. The median compressed directory is {statistics.median(directory_sizes) / 1024:.1f} KiB and the largest is {max(directory_sizes) / 1024:.1f} KiB, including its index and all name groups. Search and plan filters run locally."
    )
    print("\n## Local billing group coverage by issuer\n")
    for year, counts in sorted(examples["groupPrices"].items()):
        print(
            f"{year} catalogs include {counts['negotiated']:,} negotiated billing group prices, "
            f"{counts['fee']:,} fee schedule prices and {counts['derived']:,} derived amounts.\n"
        )
    print(
        "Prices count one provider listing and procedure per county schedule, including prices without a benefit rule. Anthem, Wellpoint, Blue Cross NC, Excellus and MVP listings include individually identified clinicians as well as billing groups. "
        "A shared schedule counts once across plans. These counts exclude Washington and ZIP-specific schedules.\n"
    )
    print(
        "Each listing is one base plan in one county in the displayed national catalogs. A match requires an applicable schedule, a listed benefit and at least one price for a related specialty. ZIP-restricted schedules and Washington’s separate calculator are excluded. If a plan has both a negotiated amount and a fee schedule for different covered services, count the listing once under negotiated. A match for one procedure does not establish network participation, coverage for other procedures or availability at a specific office. Price only counts listings with billing group amounts but no matching benefit rule for estimating the member share.\n"
    )
    totals_by_year = {}
    for key, values in examples["issuerRates"].items():
        year = key.split(" ", 2)[1]
        totals_by_year.setdefault(year, Counter()).update(values)
    for year, values in sorted(totals_by_year.items(), reverse=True):
        missing = values["total"] - sum(
            values[k] for k in ("negotiated", "fee", "derived", "priceOnly")
        )
        print(
            f"In {year} catalogs, {values['negotiated']:,} of {values['total']:,} county-plan listings "
            f"({values['negotiated'] / values['total']:.1%}) have a negotiated rate and a matching benefit. "
            f"Another {values['fee']:,} have a fee schedule, {values['derived']:,} have derived amounts and {values['priceOnly']:,} have prices only. "
            f"No local price could be linked for {missing:,} listings.\n"
        )
    print(
        "| State | Year | Issuer | Listings | Negotiated | Fee schedule | Derived | Price only | Missing |"
    )
    print("|---|---|---|---:|---:|---:|---:|---:|---:|")
    for key, values in sorted(examples["issuerRates"].items()):
        state, year, issuer = key.split(" ", 2)
        missing = values["total"] - sum(
            values[k] for k in ("negotiated", "fee", "derived", "priceOnly")
        )
        print(
            f"| {state} | {year} | {issuer} | {values['total']} | {values['negotiated']} | {values['fee']} | {values['derived']} | {values['priceOnly']} | {missing} |"
        )
    print("\n## Catalog totals\n")
    print(
        f"Local pricing covers {len(refs['codes'])} billing codes across the available schedules. {totals['visitCaps']:,} base plans have at least one annual or benefit-period visit limit in the modeled benefits. Availability varies by county and service.\n"
    )
    print(
        f"Ambetter supplies billing group rates in {len(ambetter):,} counties and Kaiser in {len(kaiser):,}. Both have data in {len(ambetter & kaiser):,} counties. Moda supplies billing group rates in {len(moda):,} counties. Blue Cross of Idaho, Louisiana Blue, McLaren, CHRISTUS, Wellmark, Excellus, Blue Shield of California, MVP Health Care, Blue Cross Nebraska, UnitedHealthcare, Premera Alaska, UPMC, Alliant, Arkansas Blue Cross, Health Advantage, Octave, Avera, Blue Cross NC, BlueCross BlueShield of Tennessee, Florida Blue, Anthem, Oscar, Cigna, HCSC, Fidelis Care, HealthPartners, Blue Cross & Blue Shield of Rhode Island, Harvard Pilgrim, Regence, BridgeSpan, Highmark, Mountain Health CO-OP and Blue Cross Blue Shield of Wyoming and North Dakota provide prices in {len(networks):,} counties. CHRISTUS prices use the issuer and state exchange network because the files list a claims payer ID in the plan ID field. UnitedHealthcare inpatient prices are hospital charges by diagnosis group and do not imply any outpatient coverage or price. UPMC outpatient endoscopy prices cover the facility charge only and require explicit setting evidence. Alliant professional prices omit the place of service and are excluded from nonlocal samples. Vermont hospital commercial prices and CDPHP office fees are shown separately and excluded from plan matches. Wellpoint, Wellmark, Blue Cross Nebraska, Anthem, the Arkansas True Blue PPO insurers, Blue Cross Blue Shield of Michigan, Cigna and Harvard Pilgrim supply fee schedules and Highmark supplies derived estimates. Both are excluded from nonlocal samples and the negotiated population metric. Idaho includes Blue Cross and CO-OP plan matches. Three reviewed 2027 Regence plans use Individual Connect network prices. Historical Regence plans require a matching plan ID and network. Sanford adds county benchmarks in {len(sanford):,} counties without a direct plan match. These examples do not establish that a specific office provides a service.\n"
    )
    print(
        f"Using the {audit['date']} CMS price snapshot, {audit['matched']:,} products match an insurer list, including {audit['measured']:,} priced per gram or milliliter. Of the matched products, {audit['priced']:,} have an interpretable cost-sharing rule on at least one standard plan. The Rx estimates column counts the {totals['pricedRx']:,} plans with at least one such product. Individual restrictions, differing rules and missing local matches can still prevent a specific estimate.\n"
    )
    print(
        f"Another {audit['confirmedNC']} Blue Cross NC plans support estimates after the visitor confirms the drug tier for Essential Q or QS. These plans are excluded from the automatic Rx estimates column.\n"
    )
    print(
        f"Another {sum(audit['manualKaiser'].values())} Kaiser plans support a prescription estimate using a pharmacy quote for a single listed tier ("
        + ", ".join(
            f"{state} {count}" for state, count in sorted(audit["manualKaiser"].items())
        )
        + "). The check uses gabapentin. These lists omit strengths, so the Rx estimates column excludes them. Confirm the dose and formulation before relying on a quote.\n"
    )
    print(
        f"{totals['extras']:,} plans have at least one searchable additional benefit. California, Colorado, DC, Georgia, Idaho, Maryland, Nevada, New Jersey, New York, Oregon, Pennsylvania, Rhode Island and Vermont use 2027 state files. Their historical 2026 catalogs are excluded from the totals.\n"
    )
    if totals["partialRx"]:
        print(
            f"Pennsylvania includes {totals['partialRx']} plans with only January 2027 IBX Value formulary changes. Missing drugs may still be covered.\n"
        )
    print(
        f"{totals['plans']:,} plans across {totals['counties']:,} county areas. {totals['rx']:,} plans have matched drug lists and {totals['denials']:,} include insurer-level denial counts. {totals['rates']:,} counties have rate examples."
    )
    print(
        f"\n{totals['clinicians']:,} clinician listings ({totals['docs']:,} matched, {totals['telehealth']:,} with Medicare telehealth evidence), {totals['Pharmacy']:,} retail pharmacy registrations ({totals['stores']:,} matched), {totals['Hospital']:,} hospitals and {totals['Health center']:,} health centers."
    )
    print(
        f"\nInsurer pharmacy tiers are available for {totals['tiered']:,} local registrations in {totals['tierCounties']:,} county areas across {totals['tieredMarkets']} markets. Of those, {totals['preferred']:,} have at least one preferred match in the default county catalog. Confirm the exact plan and drug price before filling."
    )
    print(
        f"\nMarkets with some coverage include {totals['ratesMarkets']} for prices, {totals['rxMarkets']} for drug lists, {totals['storesMarkets']} for pharmacy matches and {totals['docsMarkets']} for clinician matches."
    )

    finders = json.loads(
        subprocess.check_output(
            ["node", Path(__file__).with_name("national_pharmacy_links.mjs")]
        )
    )
    print(
        f"\nPharmacy finders and insurer resources are linked for {finders['plans']:,} default plans across {finders['markets']} markets. These {finders['destinations']} external destinations do not count as store matches."
    )
    directories = sorted((US / "standards/ambetter-network").glob("*.json"))
    listings = Counter()
    for path in directories:
        data = read(path)
        listings.update(data["categories"][row[0]][0] for row in data["rows"])
    print(
        f"\nSeparate 2027 Ambetter directories for Illinois and Kentucky cover {len(directories)} county areas with {listings.total():,} listings, including {listings['Clinician']:,} clinician and {listings['Pharmacy']:,} pharmacy locations. These counts are separate from the default catalogs above."
    )


if __name__ == "__main__":
    report()
