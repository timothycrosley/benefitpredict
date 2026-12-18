"""Command-line interface for benefitpredict."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.panel import Panel
from rich.progress import BarColumn, DownloadColumn, Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.table import Table

from benefitpredict.regions import DEFAULT_REGION, REGIONS, Region
from benefitpredict.cache import RateCache
from benefitpredict.carriers import CARRIERS, get_carrier
from benefitpredict.catalog import BUNDLES, resolve_items
from benefitpredict.models import NegotiatedRateRecord
from benefitpredict.mrf import scan_mrf_url
from benefitpredict.nppes import search_providers
from benefitpredict.plans import calculate_line_cost, get_plan_cost_sharing, select_best_rate

app = typer.Typer(
    name="benefitpredict",
    help="Estimate out-of-pocket healthcare costs across Washington ACA plans using open Transparency in Coverage (TiC) data.",
    no_args_is_help=True,
)
plans_app = typer.Typer(help="Discover Washington ACA health plans from carrier MRF indexes.")
providers_app = typer.Typer(help="Look up provider and DME supplier NPIs via CMS NPPES.")
bundles_app = typer.Typer(help="Inspect built-in procedure and supply bundles.")
cache_app = typer.Typer(help="Manage local MRF rate cache.")

app.add_typer(plans_app, name="plans")
app.add_typer(providers_app, name="providers")
app.add_typer(bundles_app, name="bundles")
app.add_typer(cache_app, name="cache")

console = Console()


@plans_app.command("list")
def list_plans(
    carrier: Annotated[str, typer.Option("--carrier", "-c", help="Carrier key (e.g. regence)")] = "regence",
    search: Annotated[str | None, typer.Option("--search", "-s", help="Filter plans by substring")] = None,
    refresh: Annotated[bool, typer.Option("--refresh", help="Force re-download of carrier MRF index")] = False,
) -> None:
    """List Washington ACA individual health plans from a carrier's TiC index."""
    adapter = get_carrier(carrier)
    with console.status(f"Loading {adapter.display_name} MRF index..."):
        plans = adapter.list_plans(market_type="individual", refresh=refresh)

    if search:
        q = search.lower()
        plans = [p for p in plans if q in p.plan_name.lower() or q in p.plan_id.lower()]

    table = Table(title=f"{adapter.display_name} — WA ACA Individual Plans ({len(plans)})")
    table.add_column("HIOS Plan ID", style="cyan", no_wrap=True)
    table.add_column("Plan Name", style="bold")
    table.add_column("Network", style="green")
    table.add_column("Deductible (Est.)", justify="right")
    table.add_column("MRF Files", justify="right")

    for p in plans:
        cs = get_plan_cost_sharing(p.plan_id, p.plan_name, carrier=p.carrier)
        table.add_row(
            p.plan_id,
            p.plan_name,
            p.network_name,
            f"${cs.deductible_individual:,.0f}",
            str(len(p.mrf_urls)),
        )
    console.print(table)


@providers_app.command("search")
def providers_search(
    query: Annotated[str, typer.Argument(help="Provider/DME supplier name or 10-digit NPI")],
    state: Annotated[str, typer.Option("--state", help="Two-letter state code")] = "WA",
    limit: Annotated[int, typer.Option("--limit", help="Maximum results")] = 25,
) -> None:
    """Search the public CMS NPPES NPI Registry for a provider or DME supplier."""
    with console.status(f"Querying CMS NPPES for '{query}' ({state})..."):
        locations = search_providers(query, state=state, limit=limit)

    if not locations:
        console.print(f"[yellow]No providers found for '{query}' in {state}.[/yellow]")
        raise typer.Exit(code=1)

    table = Table(title=f"NPPES Providers Matching '{query}' ({len(locations)})")
    table.add_column("NPI", style="cyan", no_wrap=True)
    table.add_column("Legal Name", style="bold")
    table.add_column("DBA", style="magenta")
    table.add_column("Location")
    table.add_column("Taxonomy")

    for loc in locations:
        table.add_row(
            loc.npi,
            loc.organization_name,
            ", ".join(loc.dba_names),
            f"{loc.city}, {loc.state} {loc.postal_code}".strip(),
            loc.primary_taxonomy,
        )
    console.print(table)


@bundles_app.command("list")
def bundles_list() -> None:
    """List built-in procedure and supply bundles."""
    for key, (desc, items) in BUNDLES.items():
        table = Table(title=f"Bundle: {key} — {desc}")
        table.add_column("Code", style="cyan", no_wrap=True)
        table.add_column("Item", style="bold")
        table.add_column("Category")
        table.add_column("Typical Annual Qty", justify="right")
        table.add_column("Replacement Schedule")
        for item in items:
            table.add_row(
                item.code,
                item.name,
                item.category,
                str(item.typical_annual_qty),
                item.replacement_schedule,
            )
        console.print(table)


@cache_app.command("clear")
def cache_clear() -> None:
    """Clear all locally cached negotiated rates."""
    RateCache().clear()
    console.print("[green]Cleared benefitpredict rate cache.[/green]")


@app.command("sync")
def sync_carriers(
    carriers: Annotated[
        str,
        typer.Option("--carriers", "-c", help="Comma-separated carrier keys (e.g. regence,lifewise,premera,bridgespan)"),
    ] = "regence,lifewise,premera,bridgespan",
    bundle: Annotated[str, typer.Option("--bundle", "-b", help="Bundle to sync ('all' for all 6 bundles)")] = "all",
    refresh: Annotated[bool, typer.Option("--refresh", help="Force re-scan even if already cached")] = False,
) -> None:
    """Single-pass scan of Seattle WA carrier MRFs for all shoppable bundles into the local cache."""
    items = resolve_items(bundle=bundle)
    target_codes = {item.code.upper() for item in items}
    cache = RateCache()

    for carrier_key in [c.strip().lower() for c in carriers.split(",") if c.strip()]:
        adapter = get_carrier(carrier_key)
        with console.status(f"[{carrier_key}] Loading {adapter.display_name} MRF index..."):
            plans = adapter.list_plans(market_type="individual", refresh=refresh)
        if not plans:
            console.print(f"[yellow][{carrier_key}] No individual WA plans found.[/yellow]")
            continue

        # Deduplicate MRF URLs across this carrier's individual plans (usually 1 WA file per carrier!)
        unique_urls: list[tuple[str, str, str]] = []
        seen_clean: set[str] = set()
        for p in plans:
            for u in p.mrf_urls:
                clean = u.split("?")[0]
                if clean not in seen_clean:
                    seen_clean.add(clean)
                    unique_urls.append((u, p.plan_id, p.network_name))

        for mrf_url, rep_plan_id, net_name in unique_urls:
            cache_key = f"sync:{carrier_key}:{bundle}:{mrf_url.split('?')[0]}"
            if not refresh and cache.has_scan(cache_key):
                console.print(f"[green][{carrier_key}] Already cached ({mrf_url.split('?')[0].rsplit('/', 1)[-1]})[/green]")
                continue

            filename = mrf_url.split("?")[0].rsplit("/", 1)[-1]
            with Progress(
                SpinnerColumn(),
                TextColumn("[bold blue]{task.description}"),
                BarColumn(),
                DownloadColumn(),
                TimeElapsedColumn(),
                console=console,
                transient=True,
            ) as progress:
                task_id = progress.add_task(f"[{carrier_key}] Streaming {filename}", total=None)

                def _on_progress(downloaded: int, total: int | None) -> None:
                    if total is not None:
                        progress.update(task_id, total=total, completed=downloaded)
                    else:
                        progress.update(task_id, completed=downloaded)

                def _on_status(msg: str) -> None:
                    progress.update(task_id, description=f"[{carrier_key}] {msg}")

                scan_res = scan_mrf_url(
                    mrf_url,
                    target_npis=set(),
                    target_codes=target_codes,
                    carrier=carrier_key,
                    plan_id=rep_plan_id,
                    network_name=net_name,
                    network_fallback=True,
                    on_progress=_on_progress,
                    on_status=_on_status,
                )

            extracted = scan_res.records or scan_res.network_fallback_records
            cache.save_rates(cache_key, carrier_key, mrf_url.split("?")[0], extracted)
            found_codes = len({r.billing_code for r in extracted})
            console.print(
                f"[green][{carrier_key}] Synced {filename}: {found_codes}/{len(target_codes)} codes "
                f"({len(extracted)} rate records, updated {scan_res.last_updated_on or 'unknown'})[/green]"
            )


RegionOption = Annotated[str, typer.Option("--region", help="State/county slug from the regions command")]
OutputOption = Annotated[Path | None, typer.Option("--out", "-o", help="Override the regional website folder")]


def market(slug: str) -> Region:
    if slug not in REGIONS:
        raise typer.BadParameter(f"Choose a supported region ({', '.join(REGIONS)})", param_hint="--region")
    return REGIONS[slug]


@app.command("regions")
def list_regions() -> None:
    """List supported states and counties."""
    for slug, region in REGIONS.items():
        console.print(f"{slug}  {region.name}  /{slug}/")


@app.command("refresh-area-leads")
def refresh_area_leads(out: OutputOption = None, region: RegionOption = DEFAULT_REGION) -> None:
    """List cities to check using locally ingested medical files and NPPES."""
    target = market(region)
    target.module("area_leads").refresh(target.data_output(out))


@app.command("refresh-areas")
def refresh_areas(out: OutputOption = None, region: RegionOption = DEFAULT_REGION) -> None:
    """Refresh plan enrollment counties and medical network locations."""
    target = market(region)
    target.module("areas").refresh(target.data_output(out), console.print)


@app.command("refresh-pharmacies")
def refresh_pharmacies(out: OutputOption = None, region: RegionOption = DEFAULT_REGION) -> None:
    """Refresh pharmacy listings without rebuilding medical rates."""
    target = market(region)
    target.module("pharmacies").refresh(target.data_output(out), console.print)


@app.command("build-site")
def build_site(
    out: OutputOption = None,
    region: RegionOption = DEFAULT_REGION,
    pharmacies: Annotated[bool, typer.Option("--pharmacies", help="Also download pharmacy directories")] = False,
    area_leads: Annotated[bool, typer.Option("--area-leads", help="Also refresh possible provider cities")] = False,
    skip_rates: Annotated[bool, typer.Option("--skip-rates", help="Reuse insurer rate files already ingested")] = False,
) -> None:
    """Download sources, match prices to clinics, and write regional website data."""
    from benefitpredict.warehouse import get_parquet_dir

    target = market(region)
    out = target.data_output(out)
    fetch = target.module("fetch")
    reference = fetch.fetch_reference(console.print)
    if not skip_rates:
        fetch.fetch_rates(console.print)
    meta = target.module("build").build(get_parquet_dir(), site=out, **reference)
    if pharmacies:
        refresh_pharmacies(out, region)
    if area_leads:
        refresh_area_leads(out, region)
    console.print(
        f"[green]Wrote {out}/data[/green]: {meta['plans']} plans, {meta['services']} services, {meta['drugs']} drugs, "
        f"{meta['clinics']:,} clinics, {meta['prices']:,} prices."
    )
    if meta["drugs_missing"]:
        console.print(f"[yellow]No price found for: {', '.join(meta['drugs_missing'])}[/yellow]")


@app.command("import-filings")
def import_filings(
    folder: Annotated[str, typer.Argument(help="Folder of insurer rate-schedule PDFs from the state")],
    year: Annotated[int, typer.Option(help="Plan year")] = 2027,
    region: RegionOption = DEFAULT_REGION,
) -> None:
    """Read approved premiums from the state's rate PDFs (needs pdftotext)."""
    target = market(region)
    filings = target.module("filings")
    plans = filings.parse_filings(Path(folder))
    filings.filings_path(year).write_text("[\n" + ",\n".join(json.dumps(p) for p in plans) + "\n]\n", encoding="utf-8")
    console.print(f"[green]{len(plans)} {target.name} marketplace plans saved for {year}.[/green]")


@app.command("ingest")
def ingest_warehouse(
    carriers: Annotated[
        str,
        typer.Option("--carriers", "-c", help="Comma-separated carrier keys (e.g. regence,bridgespan,lifewise,premera)"),
    ] = "regence",
    force_download: Annotated[bool, typer.Option("--force-download", help="Re-download raw MRF even if present")] = False,
) -> None:
    """Download raw carrier MRFs once and ingest EVERY billing code & provider into local Parquet via Rust."""
    from benefitpredict.warehouse import download_mrf, get_parquet_dir, get_raw_dir, run_rust_ingest

    for carrier_key in [c.strip().lower() for c in carriers.split(",") if c.strip()]:
        adapter = get_carrier(carrier_key)
        with console.status(f"[{carrier_key}] Resolving MRF URLs..."):
            plans = adapter.list_plans(market_type="individual")
        if not plans:
            console.print(f"[yellow][{carrier_key}] No WA individual plans found.[/yellow]")
            continue

        # Pick primary WA-local MRF file for this carrier
        mrf_url = plans[0].mrf_urls[0]
        clean_url = mrf_url.split("?")[0]
        filename = clean_url.rsplit("/", 1)[-1]
        raw_path = get_raw_dir() / carrier_key / filename
        out_dir = get_parquet_dir() / carrier_key

        if not raw_path.exists() or force_download:
            with Progress(
                SpinnerColumn(),
                TextColumn("[bold blue]{task.description}"),
                BarColumn(),
                DownloadColumn(),
                TimeElapsedColumn(),
                console=console,
                transient=True,
            ) as progress:
                task_id = progress.add_task(f"[{carrier_key}] Downloading {filename}", total=None)

                def _on_prog(dl: int, tot: int | None) -> None:
                    if tot is not None:
                        progress.update(task_id, total=tot, completed=dl)
                    else:
                        progress.update(task_id, completed=dl)

                download_mrf(mrf_url, raw_path, force=force_download, on_progress=_on_prog)
            console.print(f"[green][{carrier_key}] Downloaded {raw_path.name}[/green]")
        else:
            console.print(f"[dim][{carrier_key}] Using cached raw file {raw_path.name}[/dim]")

        with console.status(f"[{carrier_key}] Running Rust benefitpredict-ingest -> {out_dir}..."):
            stats = run_rust_ingest(raw_path, out_dir)

        console.print(
            f"[green][{carrier_key}] Ingested ALL {stats['items_processed']:,} codes in {stats['elapsed_seconds']:.1f}s "
            f"({stats['provider_rows']:,} providers, {stats['rate_rows']:,} rate rows, "
            f"{stats['rate_provider_rows']:,} provider links)[/green]"
        )


@app.command("query")
def query_warehouse(
    carrier: Annotated[str, typer.Option("--carrier", "-c", help="Carrier key (e.g. regence, lifewise)")] = "regence",
    code: Annotated[list[str], typer.Option("--code", help="CPT/HCPCS billing code(s)")] = ...,
    provider: Annotated[str | None, typer.Option("--provider", "-p", help="Provider name substring")] = None,
    npi: Annotated[str | None, typer.Option("--npi", help="Exact 10-digit NPI")] = None,
    billing_class: Annotated[str | None, typer.Option("--class", help="professional or institutional")] = None,
    limit: Annotated[int, typer.Option("--limit", help="Max rows to display")] = 30,
) -> None:
    """Instant (<50ms) DuckDB SQL lookup across ALL ingested billing codes & providers."""
    import time
    from benefitpredict.warehouse import query_provider_rates

    t0 = time.perf_counter()
    rows = query_provider_rates(
        carrier,
        codes=code,
        provider_query=provider,
        npi=npi,
        billing_class=billing_class,
        limit=limit,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    table = Table(
        title=f"{carrier.upper()} Parquet Warehouse Query ({len(rows)} rows in {elapsed_ms:.1f} ms)"
    )
    table.add_column("Code", style="cyan", no_wrap=True)
    table.add_column("Class")
    table.add_column("Mod", style="dim")
    table.add_column("Rate", justify="right", style="bold green")
    table.add_column("Provider / Organization", style="bold")
    table.add_column("TIN", style="dim")
    table.add_column("NPIs", justify="right")

    for r in rows:
        table.add_row(
            str(r["billing_code"]),
            str(r["billing_class"]),
            str(r["modifiers"] or "-"),
            f"${r['negotiated_rate']:,.2f}",
            str(r["business_name"]),
            str(r["tin"]),
            str(r["npi_count"]),
        )
    console.print(table)


def _make_cache_key(
    carrier: str,
    mrf_url: str,
    npis: set[str],
    codes: set[str],
    name_substrings: list[str],
) -> str:
    clean_url = mrf_url.split("?")[0]
    raw = json.dumps(
        {
            "carrier": carrier,
            "url": clean_url,
            "npis": sorted(npis),
            "codes": sorted(codes),
            "names": sorted(s.lower() for s in name_substrings),
        },
        sort_keys=True,
    )
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


@app.command("estimate")
def estimate(
    plan: Annotated[str, typer.Option("--plan", "-p", help="Plan name or HIOS ID (e.g. 'Bronze Essential 9000')")] = "Bronze Essential 9000",
    carrier: Annotated[str, typer.Option("--carrier", "-c", help="Carrier key")] = "regence",
    provider: Annotated[str, typer.Option("--provider", help="Provider/DME supplier name or NPI")] = "Performance Home Medical",
    state: Annotated[str, typer.Option("--state", help="Provider state")] = "WA",
    bundle: Annotated[str | None, typer.Option("--bundle", "-b", help="Built-in bundle name (e.g. 'cpap')")] = "cpap",
    code: Annotated[list[str] | None, typer.Option("--code", help="Additional CPT/HCPCS code(s)")] = None,
    deductible_met: Annotated[float, typer.Option("--deductible-met", help="Amount of deductible already met ($)")] = 0.0,
    oop_met: Annotated[float, typer.Option("--oop-met", help="Amount of OOP max already met ($)")] = 0.0,
    deductible_override: Annotated[float | None, typer.Option("--deductible", help="Override plan deductible ($)")] = None,
    coinsurance_override: Annotated[float | None, typer.Option("--coinsurance", help="Override post-deductible coinsurance (e.g. 0.10)")] = None,
    refresh: Annotated[bool, typer.Option("--refresh", help="Bypass cache and re-scan MRF")] = False,
    show_all_modifiers: Annotated[bool, typer.Option("--all-modifiers", help="Show all modifier variants found in MRF")] = False,
    as_json: Annotated[bool, typer.Option("--json", help="Output structured JSON")] = False,
) -> None:
    """Estimate out-of-pocket costs using live carrier Transparency in Coverage negotiated rates."""
    items = resolve_items(bundle=bundle, codes=code)
    if not items:
        console.print("[red]Please specify --bundle or at least one --code.[/red]")
        raise typer.Exit(code=1)

    adapter = get_carrier(carrier)

    # 1. Resolve plan
    with console.status(f"Resolving plan '{plan}' from {adapter.display_name}..."):
        plan_summary = adapter.find_plan(plan, market_type="individual", refresh=refresh)

    cost_sharing = get_plan_cost_sharing(
        plan_summary.plan_id,
        plan_summary.plan_name,
        carrier=carrier,
        deductible_override=deductible_override,
        coinsurance_override=coinsurance_override,
    )

    # 2. Resolve provider NPIs via CMS NPPES
    with console.status(f"Looking up '{provider}' in CMS NPPES..."):
        locations = search_providers(provider, state=state, limit=50)

    if not locations:
        console.print(f"[red]Could not find provider '{provider}' in NPPES.[/red]")
        raise typer.Exit(code=1)

    target_npis = {loc.npi for loc in locations}
    legal_names = sorted({loc.organization_name for loc in locations if loc.organization_name})
    name_substrings = [provider] + [n.split(",")[0].replace(" INC.", "").replace(" INC", "").strip() for n in legal_names]
    target_codes = {item.code.upper() for item in items}

    # 3. Extract negotiated rates (from cache or streaming MRF scan)
    cache = RateCache()
    all_rates: list[NegotiatedRateRecord] = []
    fallback_rates: list[NegotiatedRateRecord] = []
    exact_provider_matched = False

    for mrf_url in plan_summary.mrf_urls:
        cache_key = _make_cache_key(carrier, mrf_url, target_npis, target_codes, name_substrings)
        fb_cache_key = f"{cache_key}:network_fallback"
        if not refresh and cache.has_scan(cache_key):
            cached_exact = cache.get_rates(cache_key)
            if cached_exact:
                exact_provider_matched = True
                all_rates.extend(cached_exact)
            elif cache.has_scan(fb_cache_key):
                fallback_rates.extend(cache.get_rates(fb_cache_key))
            continue

        filename = mrf_url.split("?")[0].rsplit("/", 1)[-1]
        with Progress(
            SpinnerColumn(),
            TextColumn("[bold blue]{task.description}"),
            BarColumn(),
            DownloadColumn(),
            TimeElapsedColumn(),
            console=console,
            transient=True,
        ) as progress:
            task_id = progress.add_task(f"Streaming {filename}", total=None)

            def _on_progress(downloaded: int, total: int | None) -> None:
                if total is not None:
                    progress.update(task_id, total=total, completed=downloaded)
                else:
                    progress.update(task_id, completed=downloaded)

            def _on_status(msg: str) -> None:
                progress.update(task_id, description=f"{filename}: {msg}")

            scan_res = scan_mrf_url(
                mrf_url,
                target_npis=target_npis,
                target_codes=target_codes,
                business_name_substrings=name_substrings,
                carrier=carrier,
                plan_id=plan_summary.plan_id,
                network_name=plan_summary.network_name,
                network_fallback=True,
                on_progress=_on_progress,
                on_status=_on_status,
            )
        clean_src = mrf_url.split("?")[0]
        cache.save_rates(cache_key, carrier, clean_src, scan_res.records)
        if scan_res.matched_groups:
            exact_provider_matched = True
            all_rates.extend(scan_res.records)
        else:
            cache.save_rates(fb_cache_key, carrier, clean_src, scan_res.network_fallback_records)
            fallback_rates.extend(scan_res.network_fallback_records)

    active_rates = all_rates if exact_provider_matched else fallback_rates
    using_network_fallback = (not exact_provider_matched) and bool(fallback_rates)

    # 4. Group rates by billing code & calculate pre/post-deductible costs
    rates_by_code: dict[str, list[NegotiatedRateRecord]] = {}
    for r in active_rates:
        rates_by_code.setdefault(r.billing_code.upper(), []).append(r)

    lines = []
    for item in items:
        candidates = rates_by_code.get(item.code.upper(), [])
        best = select_best_rate(candidates, preferred_modifier=item.preferred_modifier)
        line = calculate_line_cost(
            item,
            best,
            cost_sharing,
            quantity=1,
            deductible_met=deductible_met,
            oop_met=oop_met,
        )
        lines.append((line, candidates))

    if as_json:
        output = {
            "plan": cost_sharing.model_dump(),
            "provider_query": provider,
            "exact_provider_matched": exact_provider_matched,
            "using_network_fallback": using_network_fallback,
            "matched_npis_count": len(target_npis),
            "legal_names": legal_names,
            "deductible_met": deductible_met,
            "oop_met": oop_met,
            "items": [
                {
                    "estimate": line.model_dump(),
                    "all_rate_variants": [c.model_dump() for c in cands],
                }
                for line, cands in lines
            ],
        }
        console.print_json(json.dumps(output))
        return

    # 5. Render Rich summary
    matched_bnames = sorted({r.business_name for r in all_rates if r.business_name})
    last_updated = next((r.last_updated_on for r in active_rates if r.last_updated_on), "unknown")
    remaining_ded = max(0.0, cost_sharing.deductible_individual - deductible_met)

    provider_status = (
        f"{provider} ({', '.join(matched_bnames or legal_names)}; {len(target_npis)} NPIs checked)"
        if exact_provider_matched
        else f"[yellow]{provider} — NOT listed directly under its {len(target_npis)} NPPES NPIs in {plan_summary.network_name} MRF[/yellow]"
    )
    header_text = (
        f"[bold]Plan:[/bold] {cost_sharing.plan_name} ({cost_sharing.plan_id}) — {adapter.display_name}\n"
        f"[bold]Network:[/bold] {plan_summary.network_name}\n"
        f"[bold]Provider:[/bold] {provider_status}\n"
        f"[bold]Deductible:[/bold] ${cost_sharing.deductible_individual:,.2f} "
        f"(Met: ${deductible_met:,.2f} | Remaining: [yellow]${remaining_ded:,.2f}[/yellow])  "
        f"[bold]OOP Max:[/bold] ${cost_sharing.oop_max_individual:,.2f}  "
        f"[bold]Post-Ded Coinsurance:[/bold] {cost_sharing.dme_coinsurance * 100:.0f}%\n"
        f"[bold]MRF Last Updated:[/bold] {last_updated}"
    )
    console.print(Panel(header_text, title="benefitpredict — WA ACA Cost Estimate", border_style="blue"))

    if using_network_fallback:
        console.print(
            Panel(
                f"[yellow]Notice:[/yellow] None of {provider}'s {len(target_npis)} NPPES NPIs "
                f"({', '.join(legal_names)}) appeared in {plan_summary.network_name}'s WA MRF provider list.\n"
                "This can happen if a DME supplier is contracted through a third-party/national DME network, "
                "bills under a different NPI/TIN, or is not in-network for this specific Individual Connect EPO plan.\n"
                "[bold]Verify in-network status directly with Regence before ordering.[/bold]\n\n"
                "Showing [bold]Regence Washington Individual Connect in-network negotiated rates[/bold] "
                "(typical fee schedule / range across in-network WA providers) below:",
                border_style="yellow",
            )
        )

    table_title = (
        "Per-Unit Negotiated Rates & Your Out-of-Pocket Cost"
        if not using_network_fallback
        else "Regence WA Individual Connect In-Network Rates (Before Deductible)"
    )
    table = Table(title=table_title)
    table.add_column("Code", style="cyan", no_wrap=True)
    table.add_column("Item", style="bold")
    table.add_column("Mod", style="dim")
    table.add_column("Negotiated Rate", justify="right", style="green")
    if using_network_fallback:
        table.add_column("Network Range", justify="right", style="dim")
    table.add_column("You Pay (1 unit)", justify="right", style="bold yellow")
    table.add_column("Plan Pays", justify="right")
    table.add_column("Typical Annual Qty", justify="right")
    table.add_column("Est. Annual You Pay", justify="right", style="yellow")
    table.add_column("Schedule", style="dim")

    for line, cands in lines:
        if line.rate is None:
            row = [
                line.item.code,
                line.item.name,
                "-",
                "[dim]Not found[/dim]",
            ]
            if using_network_fallback:
                row.append("-")
            row.extend(["-", "-", str(line.item.typical_annual_qty), "-", line.item.replacement_schedule])
            table.add_row(*row)
            continue

        mods = ",".join(line.rate.billing_code_modifiers) or "-"
        ann_line = calculate_line_cost(
            line.item,
            line.rate,
            cost_sharing,
            quantity=line.item.typical_annual_qty,
            deductible_met=deductible_met,
            oop_met=oop_met,
        )
        row = [
            line.item.code,
            line.item.name,
            mods,
            f"${line.unit_negotiated_rate:,.2f}",
        ]
        if using_network_fallback:
            dollar_vals = sorted(
                {
                    c.negotiated_rate
                    for c in cands
                    if c.negotiated_type in ("negotiated", "fee schedule", "derived")
                    and (
                        not line.item.preferred_modifier
                        or line.item.preferred_modifier in [m.upper() for m in c.billing_code_modifiers]
                        or not c.billing_code_modifiers
                    )
                }
            )
            rng = (
                f"${dollar_vals[0]:,.2f}–${dollar_vals[-1]:,.2f}"
                if len(dollar_vals) > 1
                else f"${dollar_vals[0]:,.2f}" if dollar_vals else "-"
            )
            row.append(rng)
        row.extend(
            [
                f"${line.patient_cost:,.2f}",
                f"${line.plan_pays:,.2f}",
                str(line.item.typical_annual_qty),
                f"${ann_line.patient_cost:,.2f}" if ann_line.patient_cost is not None else "-",
                line.item.replacement_schedule,
            ]
        )
        table.add_row(*row)

    console.print(table)

    if show_all_modifiers and active_rates:
        var_table = Table(title="All Negotiated Rate Variants Found in MRF (Top 40)")
        var_table.add_column("Code", style="cyan")
        var_table.add_column("Modifiers")
        var_table.add_column("Class")
        var_table.add_column("Type")
        var_table.add_column("Rate", justify="right", style="green")
        var_table.add_column("Provider Group")
        seen_rows: set[tuple] = set()
        shown = 0
        for r in sorted(active_rates, key=lambda x: (x.billing_code, x.billing_code_modifiers, x.negotiated_rate)):
            key = (r.billing_code, ",".join(r.billing_code_modifiers), r.billing_class, r.negotiated_type, r.negotiated_rate)
            if key in seen_rows:
                continue
            seen_rows.add(key)
            var_table.add_row(
                r.billing_code,
                ",".join(r.billing_code_modifiers) or "-",
                r.billing_class,
                r.negotiated_type,
                f"${r.negotiated_rate:,.2f}",
                f"{r.business_name} (ID {r.provider_group_id})",
            )
            shown += 1
            if shown >= 40:
                break
        console.print(var_table)

    if cost_sharing.notes:
        console.print(f"[dim]Note: {cost_sharing.notes}[/dim]")


if __name__ == "__main__":
    app()
